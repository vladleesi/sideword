# Web frontend

Apply this guidance only to browser scripts, styles and web assets under `app/static/`; HTML templates and their browser UI under `app/templates/`; and the published website's HTML, browser scripts, styles, metadata and web assets under `docs/`, including descendants.

## Task guidance

- Prefer semantic HTML and native controls. Check accessible names, focus,
  keyboard use and applicable loading, empty, invalid and error states. Test
  changed semantics or announcements with assistive technology. Run configured
  accessibility checks.
- Size layouts to space and content. Reuse design tokens and components.
  Check text zoom, contrast, reduced motion, themes and input methods. Preserve
  essential content and links without JavaScript under progressive enhancement.
- With visual tests, cover supported themes, widths and zoom for changed shared
  components or pages. Review diffs before updating baselines for intended changes.
- Clean up listeners, observers, timers and obsolete requests. Prevent duplicate
  subscriptions and stale overwrites. Isolate storage and network failures.
  Use passive scroll, touch and wheel listeners unless calling `preventDefault()`.
- In render-driven frameworks, derive values from inputs and shared state
  without copying into local state. Handle actions in event handlers. Reserve
  effects for external systems. Define components at module scope where
  definitions determine identity.
- Preserve history, deep links, base paths and navigation state across reloads.
  Read one-shot URL values once before startup routing rewrites the address,
  then remove them. Test direct entry.
- Measure production output before optimizing. Reserve media space, size and
  compress assets, defer noncritical work and avoid speculative preloads or
  caching. Cache immutably only at unchanging URLs. Align HTML freshness and
  asset retention so supported clients can load referenced assets.
- Verify deployed headers, redirects and routes. Never assume hosts merge
  duplicate patterns.
- Match public page titles, descriptions, canonicals, structured data, feeds
  and sitemaps to visible content.
