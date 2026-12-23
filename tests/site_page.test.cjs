const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const html = fs.readFileSync('docs/index.html', 'utf8');
const css = fs.readFileSync('docs/site.css', 'utf8');
const source = fs.readFileSync('docs/site.js', 'utf8');

function page({ clipboard = async () => {}, supported = true } = {}) {
  const nodes = new Map();
  const node = id => {
    if (!nodes.has(id)) nodes.set(id, { hidden: /tabs|copy-command/.test(id), attributes: {}, events: {},
      dataset: { command: 'docker compose up -d --build' },
      setAttribute(name, value) { this.attributes[name] = value; },
      addEventListener(name, handler) { this.events[name] = handler; }, focus() { nodes.focused = id; } });
    return nodes.get(id);
  };
  const timers = [];
  vm.runInNewContext(source, { document: { querySelector: node },
    navigator: supported ? { clipboard: { writeText: clipboard } } : {},
    window: { setTimeout: handler => timers.push(handler), clearTimeout() {} } });
  return { node, nodes, timers };
}

test('install tabs switch by click and keyboard and stay hidden without the script', () => {
  assert.match(html, /id="install-tabs"[^>]*\bhidden\b/);
  assert.doesNotMatch(html, /id="panel-(?:docker|python)"[^>]*\bhidden\b/);
  const { node, nodes } = page();
  assert.equal(node('#install-tabs').hidden, false);
  assert.equal(node('#panel-docker').hidden, false);
  assert.equal(node('#panel-python').hidden, true);
  node('#tab-python').events.click();
  assert.equal(node('#panel-docker').hidden, true);
  assert.equal(node('#tab-python').attributes['aria-selected'], 'true');
  assert.equal(node('#tab-docker').tabIndex, -1);
  let prevented = 0;
  node('#tab-python').events.keydown({ key: 'ArrowRight', preventDefault() { prevented++; } });
  assert.equal(node('#panel-docker').hidden, false);
  assert.equal(nodes.focused, '#tab-docker');
  node('#tab-docker').events.keydown({ key: 'Tab', preventDefault() { prevented++; } });
  assert.equal(prevented, 1);
});

test('the copy button reports success and failure and is offered only when it can work', async () => {
  const copied = [];
  const working = page({ clipboard: async text => { copied.push(text); } });
  await working.node('#copy-command').events.click();
  assert.deepEqual(copied, ['docker compose up -d --build']);
  assert.equal(working.node('#copy-command').textContent, 'Copied');
  working.timers.at(-1)();
  assert.equal(working.node('#copy-command').textContent, 'Copy');
  const blocked = page({ clipboard: async () => { throw new Error('denied'); } });
  await blocked.node('#copy-command').events.click();
  assert.match(blocked.node('#copy-status').textContent, /could not be copied/);
  assert.equal(page({ supported: false }).node('#copy-command').hidden, true);
});

test('page anchors, local files and metadata resolve', () => {
  const ids = [...html.matchAll(/\bid="([^"]+)"/g)].map(match => match[1]);
  assert.equal(new Set(ids).size, ids.length);
  for (const [, target] of html.matchAll(/href="#([^"]+)"/g)) assert.ok(ids.includes(target), target);
  for (const [, name] of html.matchAll(/aria-(?:labelledby|controls)="([^"]+)"/g)) assert.ok(ids.includes(name), name);
  // Addresses other pages may already link to.
  for (const id of ['privacy', 'how-it-works', 'api', 'deploy']) assert.ok(ids.includes(id), id);
  const workflow = fs.readFileSync('.github/workflows/pages.yml', 'utf8');
  for (const [, file] of [...html.matchAll(/(?:href|src)="\.\/([^"?]+)/g), ...css.matchAll(/url\("\.\/([^"]+)"/g)]) {
    assert.ok(fs.existsSync(`docs/${file}`), file);
    assert.ok(file.startsWith('fonts/') || workflow.includes(`docs/${file}`), `${file} is published`);
  }
  for (const [, file, anchor] of html.matchAll(/blob\/main\/([^"#]+)(?:#([^"]+))?"/g)) {
    assert.ok(fs.existsSync(file), file);
    if (!anchor) continue;
    const headings = [...fs.readFileSync(file, 'utf8').matchAll(/^#+ (.+)$/gm)]
      .map(match => match[1].toLowerCase().replace(/[^\w\- ]/g, '').replaceAll(' ', '-'));
    assert.ok(headings.includes(anchor), `${file}#${anchor}`);
  }
  const data = JSON.parse(/<script type="application\/ld\+json">([\s\S]*?)<\/script>/.exec(html)[1]);
  assert.equal(data['@graph'].length, 3);
  assert.match(html, /<link rel="canonical" href="https:\/\/vladleesi\.dev\/sideword\/">/);
  assert.equal([...html.matchAll(/<h1\b/g)].length, 1);
  assert.doesNotMatch(html, /\s(?:style|on[a-z]+)="/);
});
