"""Client/invite structure, local assets and unchanged admin sign-in."""

import re
from html.parser import HTMLParser
from pathlib import Path

from fastapi.testclient import TestClient

from app.main import create_app

ROOT = Path(__file__).resolve().parents[1]


class Structure(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.stack = []
        self.nodes = []
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        node = {"tag": tag, "attrs": dict(attrs), "parents": self.stack.copy()}
        self.nodes.append(node)
        if tag not in {"input", "meta", "link", "br", "hr", "img"}:
            self.stack.append(node)

    def handle_endtag(self, tag):
        if self.stack and self.stack[-1]["tag"] == tag:
            self.stack.pop()

    def by_id(self, identifier):
        matches = [node for node in self.nodes if node["attrs"].get("id") == identifier]
        assert len(matches) == 1
        return matches[0]


def test_client_retains_controls_accessibility_and_separate_mobile_views():
    html = (ROOT / "app/templates/client.html").read_text()
    tree = Structure(html)
    ids = [node["attrs"]["id"] for node in tree.nodes if "id" in node["attrs"]]
    assert len(ids) == len(set(ids))
    for identifier in (
        "activation-form", "invite-token", "display-name", "join-password",
        "display-name-error", "activation-error", "reconnect-session", "setup-panel",
        "client-panel", "chat-list", "refresh-button", "participant-count",
        "conversation-kind", "conversation-title", "participant-keys", "message-list",
        "message-form", "message-input", "send-button", "pending-sends",
        "pending-send-list", "retry-pending-sends", "reset-button", "identity-label",
        "connection-state", "status-message", "error-message",
    ):
        tree.by_id(identifier)
    grid = tree.by_id("client-panel")
    assert grid["attrs"]["data-mobile-view"] == "chats"
    # Unsent messages sit directly above the composer; the phone list repeats their count.
    pending = tree.by_id("pending-sends")
    assert pending["parents"][-1] is tree.by_id("conversation")
    assert tree.by_id("conversation")["parents"][-1] is grid
    tree.by_id("unsent-summary")
    warning = tree.by_id("key-change-warning")
    assert warning["attrs"]["role"] == "alert"
    assert all(node["tag"] != "dialog" for node in warning["parents"])
    for identifier in ("device-settings", "conversation-details", "message-details"):
        dialog = tree.by_id(identifier)
        assert dialog["tag"] == "dialog"
        tree.by_id(dialog["attrs"]["aria-labelledby"])
    assert tree.by_id("participant-keys")["parents"][2]["attrs"]["id"] == "conversation-details"
    assert tree.by_id("message-list")["attrs"]["role"] == "log"
    assert tree.by_id("message-list")["attrs"]["aria-live"] == "polite"
    assert tree.by_id("message-input")["attrs"]["maxlength"] == "16000"
    waiting = tree.by_id("waiting-notice")
    assert "hidden" in waiting["attrs"]
    assert waiting["attrs"]["role"] == "status"
    assert waiting["attrs"]["aria-live"] == "polite"
    assert waiting["attrs"]["aria-atomic"] == "true"
    assert "waiting-notice" in tree.by_id("message-input")["attrs"]["aria-describedby"].split()
    assert "You're the only person in this conversation." in html
    assert "once someone else joins using a room invite." in html
    assert "Enter to send, Shift+Enter for a new line" in html
    assert tree.by_id("display-name-error")["attrs"]["role"] == "alert"
    assert tree.by_id("error-message")["attrs"]["role"] == "alert"
    for identifier, name in (("device-settings-button", "Device settings"),
                             ("conversation-details-button", "Conversation details")):
        button = tree.by_id(identifier)
        assert button["attrs"]["aria-label"] == name
        icons = [node for node in tree.nodes if node["tag"] == "svg"
                 and node["parents"][-1] is button]
        assert len(icons) == 1
        assert icons[0]["attrs"]["aria-hidden"] == "true"
        assert icons[0]["attrs"]["focusable"] == "false"
    assert tree.by_id("back-to-chats")["attrs"]["aria-label"] == "Back to conversations"
    assert "Web client · " in html and "unaudited" not in html
    assert "hidden" in tree.by_id("setup-panel")["attrs"]
    assert "hidden" not in tree.by_id("loading-panel")["attrs"]
    assert tree.by_id("loading-panel")["attrs"]["role"] == "status"
    progress = [node for node in tree.nodes if node["tag"] == "progress"]
    assert len(progress) == 1
    assert tree.by_id("loading-panel") in progress[0]["parents"]
    assert progress[0]["attrs"]["aria-label"] == "Restoring conversations"
    assert "value" not in progress[0]["attrs"]
    assert "aria-valuenow" not in progress[0]["attrs"]
    assert "First-use key pinning is not identity verification." in html
    assert html.index('/static/appearance.js') < html.index('/static/client.css')
    assert all(node["attrs"].get("src", "").startswith("/static/")
               for node in tree.nodes if node["tag"] == "script")
    assert not any("style" in node["attrs"] or any(key.startswith("on") for key in node["attrs"])
                   for node in tree.nodes)


def test_viewport_and_full_technical_value_styles():
    css = (ROOT / "app/static/client.css").read_text()
    assert "height: 100dvh" in css
    # iOS keyboards pan the visual viewport; the fixed workspace follows its offset.
    assert ".messenger { position: fixed; top: var(--visual-viewport-offset-top, 0px);" in css
    assert "text-size-adjust: 100%" in css
    assert "touch-action: manipulation" in css
    assert "grid-template-columns: 300px minmax(0, 1fr)" in css
    assert '[data-mobile-view="chats"] .conversation { display: none; }' in css
    assert '[data-mobile-view="conversation"] .chat-sidebar { display: none; }' in css
    assert "white-space: pre-wrap" in css
    assert "overflow-wrap: anywhere" in css
    assert "prefers-reduced-motion" in css
    assert 'data-theme="dark"' in css
    # One-line names and previews may be shortened; fingerprints, IDs and tokens never are.
    shortened = [line.split("{")[0] for line in css.splitlines()
                 if "text-overflow: ellipsis" in line]
    assert shortened
    assert not any(name in selector for selector in shortened
                   for name in ("technical", "code", "fingerprint", "device-id", "participant"))
    assert ".technical-details code.fingerprint { box-sizing: content-box; width: 24ch;" in css
    assert "gradient(" not in css


def test_client_fonts_are_local_and_allowed_by_its_csp():
    with TestClient(create_app(), base_url="https://testserver") as client:
        response = client.get("/client")
        assert response.status_code == 200
        assert response.headers["cache-control"] == "no-store"
        policy = response.headers["content-security-policy"]
        for directive in ("default-src 'none'", "script-src 'self'", "style-src 'self'",
                          "font-src 'self'", "base-uri 'none'", "frame-ancestors 'none'"):
            assert directive in policy
        assert "unsafe-inline" not in policy
        directives = {
            parts[0]: parts[1:]
            for directive in policy.split(";") if (parts := directive.split())
        }
        assert directives["img-src"] == ["'self'", "data:", "blob:"]
        assert directives["connect-src"] == ["'self'"]
        assert directives["object-src"] == ["'none'"]
        assert all("blob:" not in values for name, values in directives.items()
                   if name != "img-src")
        assert "unsafe-eval" not in policy
        assert not any("http:" in value or "https:" in value
                       for values in directives.values() for value in values)
        assert client.get("/static/client-media.js").status_code == 200
        assert (response.text.index("/static/client-media.js")
                < response.text.index("/static/client.js"))
        # Link cards are local: no remote image, frame or connect sources are allowed.
        assert client.get("/static/client-links.js").status_code == 200
        assert (response.text.index("/static/client-links.js")
                < response.text.index("/static/client.js"))
        # Link previews are on by default.
        assert ('id="link-previews-on" type="radio" name="link-previews" value="on" checked'
                in response.text)
        assert 'id="external-link-note"' in response.text
        for name in ("IBMPlexSans-Regular.woff2", "IBMPlexSans-Medium.woff2",
                     "IBMPlexSans-SemiBold.woff2", "IBMPlexMono-Regular.woff2", "OFL.txt"):
            asset = client.get(f"/static/fonts/{name}")
            assert asset.status_code == 200
            assert asset.content == (ROOT / "docs/fonts" / name).read_bytes()
        assert client.get("/static/appearance.js").status_code == 200


def test_admin_pages_use_admin_palette_icons_and_other_pages_keep_shared_mark():
    with TestClient(create_app(), base_url="https://testserver") as client:
        admin = client.get("/admin/login").text
        for asset in ("admin-mark.svg", "admin-apple-touch-icon.png"):
            assert f"/static/{asset}?v=1" in admin
            assert client.get(f"/static/{asset}").status_code == 200
        assert "/static/mark.svg" not in admin
        assert "/static/apple-touch-icon.png" not in admin
        mark = (ROOT / "app/static/admin-mark.svg").read_text()
        for color in ("#3A5BD9", "#FFFFFF", "#7893F5", "#0B0D14"):
            assert color in mark
        for page in ("/", "/client"):
            text = client.get(page).text
            assert "/static/mark.svg?v=1" in text
            assert "admin-mark.svg" not in text and "admin-apple-touch-icon" not in text


def test_admin_login_retains_original_styles_fields_csrf_and_errors():
    with TestClient(create_app(), base_url="https://testserver") as client:
        response = client.get("/admin/login")
        assert response.status_code == 200
        assert response.headers["cache-control"] == "no-store"
        tree = Structure(response.text)
        forms = [node for node in tree.nodes if node["tag"] == "form"]
        assert len(forms) == 1
        assert forms[0]["attrs"]["action"] == "/admin/login"
        assert forms[0]["attrs"]["method"] == "post"
        inputs = {node["attrs"].get("name"): node["attrs"] for node in tree.nodes
                  if node["tag"] == "input"}
        assert inputs["csrf_token"]["value"] == client.cookies.get("sideword_csrf")
        assert inputs["username"]["autocomplete"] == "username"
        assert "autofocus" in inputs["username"]
        assert inputs["password"]["autocomplete"] == "current-password"
        assert "admin.css" in response.text
        assert "client.css" not in response.text
        assert "appearance.js" not in response.text
        rejected = client.post("/admin/login", data={
            "csrf_token": inputs["csrf_token"]["value"],
            "username": "no-such-admin", "password": "incorrect-password",
        }, headers={"Origin": "https://testserver"})
        assert rejected.status_code == 401
        assert any(node["attrs"].get("class") == "alert" for node in Structure(rejected.text).nodes)
        assert "Invalid username or password." in rejected.text


def test_invite_landing_has_local_assets_and_password_guidance():
    html = (ROOT / "app/templates/landing.html").read_text()
    assert html.index("appearance.js") < html.index("client.css")
    assert "invite-landing.js" in html
    assert 'id="invite-password" hidden' in html
    assert "Opening this page does not reserve a participant slot." in html
    assert len([node for node in Structure(html).nodes
                if node["attrs"].get("name") == "appearance"]) == 3


def test_message_details_structure_and_theme_confirmation_styles():
    tree = Structure((ROOT / "app/templates/client.html").read_text())
    details = tree.by_id("message-details")
    assert details["tag"] == "dialog"
    for identifier in ("message-details-status", "message-details-time",
                       "message-details-recipients", "message-details-note"):
        assert details in tree.by_id(identifier)["parents"]
    # Production dialogs show delivery state only; internal IDs are not displayed.
    html = (ROOT / "app/templates/client.html").read_text()
    for removed in ("message-details-technical", "Technical details", "session-countdown",
                    "Display names are labels"):
        assert removed not in html
    css = (ROOT / "app/static/client.css").read_text()
    assert ".message-status.status-read { color: var(--signature); }" in css
    assert "--signature: var(--accent-foreground)" in css
    assert ".message-details::backdrop" in css
    assert "max-height: 80dvh" in css
    assert "font-family: var(--sans)" in css


def test_messages_use_one_column_with_status_and_reactions_below_bubbles():
    css = (ROOT / "app/static/client.css").read_text()
    assert "--column-inset: max(1.5rem, calc((100% - 1080px) / 2));" in css
    assert ".message-list > :first-child { margin-top: auto; }" in css
    assert ".message.mine { align-items: flex-end; }" in css
    assert ".message.continuation { margin-top: .25rem; }" in css
    assert ".message[data-day]::before { content: attr(data-day);" in css
    assert ("width: fit-content; min-width: 0; max-width: min(78%, var(--bubble-text)); "
            "padding: .5rem .75rem;") in css
    # Touch and narrow layouts leave room for the visible action beside each bubble.
    touch_width = "max-width: min(86%, calc(100% - 50px), var(--bubble-text));"
    assert css.count(f".message-bubble {{ {touch_width} }}") == 2
    assert ".message-content { display: block; white-space: pre-wrap" in css
    assert ".message-meta { display: flex; flex-wrap: wrap;" in css
    # Status is outside the bubble, so nothing reserves space inside the text any more.
    assert ".message-content::after" not in css
    assert '.message-status svg[data-icon="double-check"] { width: 18px; height: 11px; }' in css


def test_file_cards_and_images_share_one_layout_for_both_senders():
    css = (ROOT / "app/static/client.css").read_text()
    assert ("grid-template-columns: 32px minmax(0, 1fr) 44px; align-items: center; "
            "column-gap: .75rem;") in css
    assert ".media-preview:empty { display: none; }" in css
    assert ".attachment-card .attachment-download { width: 44px; min-height: 44px;" in css
    # Text, preview and file end at the same edge because the bubble sets the only width.
    assert (".message-bubble:has(> .link-card), .message-bubble.attachment-card "
            "{ width: var(--bubble-card); }") in css
    assert ".link-card { display: block; width: 100%;" in css
    assert "-webkit-line-clamp: 3; line-clamp: 3;" in css
    assert "-webkit-line-clamp: 4; line-clamp: 4;" in css
    # Hard offset shadows only; the interface has no blur, gradients or pictures of people.
    shadows = [line for line in css.splitlines() if "box-shadow" in line]
    assert shadows and all("0 var(--surface-alt)" in line or "box-shadow: none" in line
                           for line in shadows)
    assert "avatar" not in css


def test_client_pages_show_the_application_version_once():
    from app.version import __version__
    with TestClient(create_app(), base_url="https://testserver") as client:
        pages = [client.get("/client").text, client.get("/l").text]
    for page in pages:
        assert f'<span class="app-version">v{__version__}</span>' in page
        assert page.count('class="app-version"') == 1


def test_admin_pages_show_the_application_version_in_the_top_bar():
    from app.version import __version__
    with TestClient(create_app(), base_url="https://testserver") as client:
        page = client.get("/admin/login").text
    assert f'<span class="app-version">v{__version__}</span>' in page
    assert page.count('class="app-version"') == 1


def test_image_previews_use_a_frame_filling_skeleton_with_reduced_motion_support():
    css = (ROOT / "app/static/client.css").read_text()
    assert (".media-preview > .media-loading { position: relative; align-self: stretch; "
            "flex: 1;") in css
    assert "animation: media-pulse 1.6s ease-in-out infinite;" in css
    assert "animation: media-fade-in .25s ease-out; }" in css
    reduced = css.split("@media (prefers-reduced-motion: reduce)")[1].split("@media")[0]
    for selector in (".media-preview > .media-loading::before", ".media-image", ".emoji-picker",
                     ".reaction-picker", ".reply-preview", ".message-bubble.reply-highlight"):
        assert selector in reduced
    # The glyph is an inline data image, which the client CSP already allows for images.
    assert 'mask: url("data:image/svg+xml,' in css


def test_client_pages_share_the_current_stylesheet_and_viewport_fallbacks():
    client_html = (ROOT / "app/templates/client.html").read_text()
    landing_html = (ROOT / "app/templates/landing.html").read_text()
    revision = re.search(r"client\.css\?v=(\d+)", client_html)[1]
    assert f"client.css?v={revision}" in landing_html
    css = (ROOT / "app/static/client.css").read_text()
    # Every dynamic-viewport size has a classic viewport fallback for older engines.
    for line in css.splitlines():
        for match in re.finditer(r"([a-z-]+):\s*([^;{}]*\d+dvh[^;{}]*);", line):
            earlier = re.findall(rf"(?:^|[;{{\s]){re.escape(match[1])}:\s*([^;{{}}]*);",
                                 line[:match.start()])
            assert any(re.search(r"\d+vh\b", value) for value in earlier), line


def test_emoji_picker_is_local_accessible_and_follows_the_composer():
    html = (ROOT / "app/templates/client.html").read_text()
    tree = Structure(html)
    form = tree.by_id("message-form")
    button = tree.by_id("emoji-button")
    picker = tree.by_id("emoji-picker")
    assert form in button["parents"] and form in picker["parents"]
    assert button["attrs"]["type"] == "button"
    assert button["attrs"]["aria-label"] == "Emoji"
    assert button["attrs"]["aria-expanded"] == "false"
    assert button["attrs"]["aria-controls"] == "emoji-picker"
    assert "disabled" in button["attrs"]
    icons = [node for node in tree.nodes if node["tag"] == "svg" and node["parents"][-1] is button]
    assert len(icons) == 1 and icons[0]["attrs"]["aria-hidden"] == "true"
    assert "hidden" in picker["attrs"] and picker["attrs"]["aria-label"] == "Emoji picker"
    # The picker follows the field and Send in DOM order, so focus order matches the layout.
    order = [node["attrs"].get("id") for node in tree.nodes]
    expected = ["attachment-button", "emoji-button", "message-input", "send-button", "emoji-picker"]
    assert [order.index(identifier) for identifier in expected] == sorted(
        order.index(identifier) for identifier in expected)
    search = tree.by_id("emoji-search")
    assert picker in search["parents"]
    assert search["attrs"]["aria-label"] == "Search emoji"
    assert search["attrs"]["maxlength"] == "40"
    assert tree.by_id("emoji-status")["attrs"]["role"] == "status"
    assert html.index("/static/client-emoji.js") < html.index("/static/client.js")
    script = (ROOT / "app/static/client-emoji.js").read_text()
    # DOM properties only; the catalog is the file's only request and needs no credentials.
    for sink in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval(",
                 "new Function", "http:", "https:"):
        assert sink not in script
    assert 'CATALOG_URL = "/static/emoji-catalog.json?v=1"' in script
    assert 'credentials: "omit"' in script


def test_emoji_picker_floats_within_the_visible_area_and_large_emoji_drop_the_bubble():
    css = (ROOT / "app/static/client.css").read_text()
    # Anchored above the field, so it never covers what is being typed, even with a keyboard open.
    assert (".emoji-picker { position: absolute; z-index: 3; bottom: calc(100% + 8px); "
            "left: var(--column-inset);") in css
    assert ("height: min(22rem, 46vh); height: min(22rem, 46dvh); "
            "max-height: calc(var(--visual-viewport-height, 100vh) - 7rem);") in css
    assert (".emoji-grid { position: relative; min-height: 0; overflow-y: auto; "
            "overscroll-behavior: contain; }") in css
    assert "grid-template-columns: repeat(8, minmax(0, 1fr))" in css
    assert ('.message-bubble.emoji-only, .message.mine .message-bubble.emoji-only { '
            'padding: 0 .1rem; background: transparent;') in css
    assert '--emoji: "Apple Color Emoji", "Segoe UI Emoji", "Noto Color Emoji", sans-serif;' in css


def test_emoji_catalog_is_a_cached_public_static_file_under_the_unchanged_csp():
    with TestClient(create_app(), base_url="https://testserver") as client:
        page = client.get("/client")
        policy = page.headers["content-security-policy"]
        assert "connect-src 'self'" in policy and "trusted-types 'none'" in policy
        catalog = client.get("/static/emoji-catalog.json?v=1", headers={"Accept-Encoding": "gzip"})
        script = client.get("/static/client-emoji.js?v=1")
    assert catalog.status_code == 200 and script.status_code == 200
    assert catalog.headers["content-type"].startswith("application/json")
    assert catalog.headers["content-encoding"] == "gzip"
    assert catalog.headers["cache-control"] == "public, max-age=3600, must-revalidate"
    assert [group[0] for group in catalog.json()] == [
        "smileys", "nature", "food", "activities", "travel", "objects", "symbols", "flags"]


def test_reaction_layout_keeps_touch_targets_and_accessible_states():
    css = (ROOT / "app/static/client.css").read_text()
    # The picker floats beside the message instead of resizing the bubble.
    assert ".reaction-picker { position: fixed; z-index: 3;" in css
    assert (".reaction-option { display: grid; place-items: center; "
            "width: 44px; height: 44px;") in css
    assert (".reaction-trigger, .reply-action { display: grid; place-items: center; "
            "width: 44px; height: 44px;") in css
    # Touch keeps one action visible beside bubbles; reply is reached through the quick bar.
    touch = css.split("@media (hover: none)")[1].split("@media")[0]
    assert "opacity: .7" in touch and ".reply-action { display: none; }" in touch
    assert ".reaction-trigger:disabled, .reply-action:disabled { display: none; }" in css
    assert '.reaction-chip[aria-pressed="true"], .reaction-option[aria-pressed="true"]' in css
    assert '.reaction-chip.reaction-unsent::after { content: "not sent"; }' in css
    script = (ROOT / "app/static/client.js").read_text()
    assert "innerHTML" not in script and "insertAdjacentHTML" not in script


def test_reply_preview_and_quote_keep_composer_and_card_layouts():
    html = (ROOT / "app/templates/client.html").read_text()
    tree = Structure(html)
    preview = tree.by_id("reply-preview")
    assert tree.by_id("message-form") in preview["parents"] and "hidden" in preview["attrs"]
    cancel = tree.by_id("reply-cancel")
    assert cancel["attrs"]["type"] == "button" and cancel["attrs"]["aria-label"] == "Cancel reply"
    assert "reply-preview" in tree.by_id("message-input")["attrs"]["aria-describedby"].split()
    order = [node["attrs"].get("id") for node in tree.nodes]
    assert order.index("reply-preview") < order.index("message-input")
    css = (ROOT / "app/static/client.css").read_text()
    assert ".reply-quote-text { display: -webkit-box;" in css
    assert "-webkit-line-clamp: 2; line-clamp: 2;" in css
    assert ".reply-quote.reply-unavailable { border-left-color: var(--control-border);" in css


def test_controls_added_by_the_redesign_are_labelled_and_reachable():
    tree = Structure((ROOT / "app/templates/client.html").read_text())
    for node in tree.nodes:
        if node["tag"] == "button":
            assert node["attrs"]["type"] in {"button", "submit"}
        if "icon-button" in node["attrs"].get("class", "").split():
            assert node["attrs"]["aria-label"]
        if node["tag"] == "svg":
            assert node["attrs"]["aria-hidden"] == "true"
    # The key warning is announced from outside any dialog, next to the way to resolve it.
    banner = tree.by_id("key-banner")
    assert "hidden" in banner["attrs"]
    assert banner in tree.by_id("key-change-warning")["parents"]
    assert banner in tree.by_id("compare-fingerprints")["parents"]
    for identifier in ("verification-chip", "compare-fingerprints"):
        assert tree.by_id(identifier)["attrs"]["aria-controls"] == "conversation-details"
    # Appearance and device reset stay reachable before a conversation is open.
    gate = tree.by_id("gate-settings-button")
    assert gate["attrs"]["aria-controls"] == "device-settings"
    assert tree.by_id("client-panel") not in gate["parents"]
    # Every token pair used for text keeps a contrast ratio of at least 4.5 to 1.
    css = (ROOT / "app/static/client.css").read_text()
    light = css.split(":root {")[1].split("}")[0]
    dark = css.split('[data-theme="dark"] {')[1].split("}")[0]
    tokens = {name: dict(re.findall(r"--([a-z-]+): (#[0-9A-F]{6});", block))
              for name, block in (("light", light), ("dark", dark))}
    tokens["dark"] = tokens["light"] | tokens["dark"]
    for name, values in tokens.items():
        for text, backgrounds in {
            "text": ("bg", "surface", "surface-alt"), "muted": ("bg", "surface", "surface-alt"),
            "accent-foreground": ("bg", "surface"), "success": ("bg", "surface"),
            "mine-text": ("mine",), "mine-muted": ("mine",),
            "accent-text": ("accent", "accent-hover"),
        }.items():
            for background in backgrounds:
                assert contrast(values[text], values[background]) >= 4.5, (name, text, background)


def contrast(first, second):
    def luminance(color):
        channels = [int(color[index:index + 2], 16) / 255 for index in (1, 3, 5)]
        linear = [value / 12.92 if value <= .04045 else ((value + .055) / 1.055) ** 2.4
                  for value in channels]
        return .2126 * linear[0] + .7152 * linear[1] + .0722 * linear[2]
    lighter, darker = sorted((luminance(first), luminance(second)), reverse=True)
    return (lighter + .05) / (darker + .05)
