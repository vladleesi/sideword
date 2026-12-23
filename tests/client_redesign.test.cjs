const { test } = require('node:test');
const assert = require('node:assert/strict');

const { client } = require('./client_dom.cjs');

const DAY = 86400000;
const listRow = (app, index) => app.nodes.get('#chat-list').children[index].children[0];
const part = (row, name) => row.children[1].children.find(node => node.className === name || node.tagName === name);
const settle = () => new Promise(resolve => setImmediate(resolve));
const quiet = 'persistHistoryEntry = async () => {};';

// IndexedDB stand-in for the verification marks: plain get and put with commit on completion.
function markStorage(app) {
  app.run(`globalThis.marks = new Map(); identity.publicKey = 'own-key';
    putDatabaseValue = async (key, value) => { marks.set(key, value); };
    openDatabase = async () => ({ close() {}, transaction() {
      const requests = [];
      const transaction = { objectStore: () => ({ get(key) {
        const request = { key }; requests.push(request); return request; } }) };
      Promise.resolve().then(() => {
        for (const request of requests) { request.result = marks.get(request.key); request.onsuccess(); }
        transaction.oncomplete();
      });
      return transaction;
    } });`);
}

test('conversation rows show initials, the latest message, its author and unread counts', async () => {
  const app = client();
  await app.run(`${quiet}
    chats.push({ id: 8, title: null, chat_type: 'personal', participants: [chats[0].participants[0],
      { public_id: 'mara', display_name: 'Mara' }] });
    (async () => {
      for (const [chatId, id, sender, text] of [[7, 'a', 'peer-b', '<img src=x>'], [8, 'b', 'mara', 'First'], [8, 'c', 'mara', 'Did you get the keys?']]) {
        await appendMessage(chatId, { id, kind: 'theirs', senderPublicId: sender, text, createdAt: Date.now(),
          delivery: { delivery_id: id.repeat(32), chat_id: chatId, client_message_id: id, sender_public_id: sender } });
      }
    })()`);
  await settle();
  const [group, personal] = [listRow(app, 0), listRow(app, 1)];
  assert.equal(personal.children[0].textContent, 'M');
  assert.equal(part(personal, 'strong').textContent, 'Mara');
  assert.equal(part(personal, 'chat-preview').textContent, 'Did you get the keys?');
  assert.equal(part(personal, 'chat-badge').textContent, '2 unread');
  assert.match(personal.className, /unread/);
  // Group rows name the author; everything stays text.
  assert.equal(part(group, 'chat-preview').textContent, '<b>Alex</b>: <img src=x>');
  assert.equal(part(group, 'chat-preview').children.length, 0);
  assert.equal(app.nodes.get('#chats-heading').textContent, 'Conversations · 2');
  // A recorded view clears the badge without waiting for the server.
  await app.run(`(async () => { for (const id of ['b', 'c']) await appendMessage(8, { id: 'viewed:' + id, kind: 'viewed',
    delivery: { delivery_id: id.repeat(32), chat_id: 8, client_message_id: id, sender_public_id: 'mara' } }); })()`);
  await settle();
  assert.equal(part(listRow(app, 1), 'chat-badge'), undefined);
  await app.run("appendMessage(8, { id: 'mine', kind: 'mine', text: 'Yes', createdAt: Date.now() })");
  await settle();
  assert.equal(part(listRow(app, 1), 'chat-preview').textContent, 'You: Yes');
});

test('the preview is the last message of the timeline even when an older one arrives late', async () => {
  const app = client();
  await app.run(`${quiet} (async () => {
    const at = (id, time) => ({ id, kind: 'theirs', senderPublicId: 'peer-b', text: id, createdAt: time, sentAt: time });
    await appendMessage(7, { id: 'outgoing:m', kind: 'mine', clientMessageId: 'm', recipients: ['peer-b'], text: 'accepted later', createdAt: 1000 });
    await appendMessage(7, at('newer', 5000));
    await appendMessage(7, { id: 'acceptance', kind: 'acceptance', clientMessageId: 'm', recipients: ['peer-b'],
      deliveries: { 'peer-b': 'a'.repeat(32) }, createdAt: 9000 });
  })()`);
  await settle();
  const shown = app.nodes.get('#message-list').children.at(-1).messageContent.textContent;
  assert.equal(part(listRow(app, 0), 'chat-preview').textContent.endsWith(shown), true, shown);
  assert.equal(shown, 'accepted later');
});

test('conversation rows explain waiting, closed and changed-key conversations', () => {
  const app = client();
  app.run('chats[0].participants[1].key_changed = true; selectChat(7);');
  assert.equal(part(listRow(app, 0), 'chat-preview').textContent, 'Key changed · messaging blocked');
  assert.match(listRow(app, 0).className, /key-changed/);
  app.run("chats[0].participants[1].key_changed = false; chats[0].closed_at = '2026-10-08T00:00:00Z'; selectChat(7);");
  assert.match(part(listRow(app, 0), 'chat-preview').textContent, /^Closed · history kept/);
  assert.equal(app.nodes.get('#message-form').hidden, true);
  assert.equal(app.nodes.get('#closed-notice').hidden, false);
  app.run('chats[0].closed_at = null; chats[0].participants.splice(1); selectChat(7);');
  assert.equal(part(listRow(app, 0), 'chat-preview').textContent, 'Waiting for others to join');
  assert.equal(app.nodes.get('#message-form').hidden, false);
  assert.equal(app.nodes.get('#closed-notice').hidden, true);
});

test('unread closed conversations never show a badge that cannot be cleared', async () => {
  const app = client();
  await app.run(`${quiet} chats[0].closed_at = '2026-10-08T00:00:00Z';
    appendMessage(7, { id: 'a', kind: 'theirs', senderPublicId: 'peer-a', text: 'late', createdAt: 5,
      delivery: { delivery_id: 'a'.repeat(32), chat_id: 7, client_message_id: 'a', sender_public_id: 'peer-a' } })`);
  await settle();
  assert.equal(app.run('unreadCount(chats[0])'), 0);
});

test('only the first message of a day carries a date and a new day starts a new group', () => {
  const app = client({ locale: 'en-GB', timeZone: undefined });
  const noon = new Date(); noon.setHours(12, 0, 0, 0);
  const midnight = new Date(noon); midnight.setHours(0, 0, 0, 0);
  app.run('entries => { messagesByChat.set(7, entries); renderMessages(); }')([
    { id: 'old', kind: 'theirs', senderPublicId: 'peer-a', text: 'a', createdAt: Date.UTC(2025, 0, 2, 12) },
    { id: 'before', kind: 'theirs', senderPublicId: 'peer-a', text: 'b', createdAt: midnight - 60000 },
    { id: 'after', kind: 'theirs', senderPublicId: 'peer-a', text: 'c', createdAt: +midnight + 60000 },
    { id: 'same', kind: 'theirs', senderPublicId: 'peer-a', text: 'd', createdAt: +midnight + 120000 },
  ]);
  const rows = app.nodes.get('#message-list').children;
  assert.deepEqual(rows.map(row => row.dataset.day), ['2 January 2025', 'Yesterday', 'Today', undefined]);
  assert.equal(rows[2].messageHeader.sender.hidden, false);
  assert.match(rows[3].className, /continuation/);
  // An older message arriving late takes the date over from the one it precedes.
  app.run("messagesByChat.get(7).push({ id: 'earlier', kind: 'theirs', senderPublicId: 'peer-a', text: 'e', createdAt: "
    + `${+midnight + 30000} }); renderMessages();`);
  assert.deepEqual(rows.map(row => row.dataset.day), ['2 January 2025', 'Yesterday', 'Today', undefined, undefined]);
  assert.equal(app.run('chatListTime')(+noon - 400 * DAY, new Map()).includes(':'), false);
});

test('own messages show the time of their state and offer a retry only after a failure', async () => {
  const app = client({ locale: 'en-GB', timeZone: 'UTC' });
  await app.run(`${quiet} (async () => {
    chats[0].participants.splice(2); selectChat(7);
    await appendMessage(7, { id: 'outgoing:m', kind: 'mine', clientMessageId: 'm', recipients: ['peer-a'], text: 'hi',
      createdAt: Date.UTC(2026, 9, 7, 11) });
    outgoingAttempts.set(metadataKey(7, 'm'), 'failed'); renderMessages();
  })()`);
  const footer = app.nodes.get('#message-list').firstChild.messageFooter;
  assert.equal(footer.indicator.textContent, 'Failed');
  assert.equal(footer.retry.hidden, false);
  app.run('globalThis.retried = 0; synchronize = async () => { retried++; };');
  footer.retry.emit('click', { stopPropagation() {} });
  assert.equal(app.run('retried'), 1);
  await app.run(`appendMessage(7, { id: 'acceptance', kind: 'acceptance', clientMessageId: 'm', recipients: ['peer-a'],
    deliveries: { 'peer-a': 'a'.repeat(32) }, createdAt: Date.UTC(2026, 9, 7, 11, 1) })`);
  assert.equal(footer.indicator.textContent, 'Sent · 11:01');
  assert.equal(footer.retry.hidden, true);
  for (const [stage, minute, text] of [['delivered', 5, 'Delivered · 11:05'], ['read', 9, 'Read · 11:09']]) {
    await app.run(`appendMessage(7, { id: '${stage}', kind: 'receipt', receiptKind: '${stage}', readerPublicId: 'peer-a',
      clientMessageId: 'm', messageDeliveryId: 'a'.repeat(32), confirmedAt: Date.UTC(2026, 9, 7, 11, ${minute}), createdAt: 1 })`);
    assert.equal(footer.indicator.textContent, text);
  }
  assert.match(footer.indicator.title, /^Sent /);
});

test('verification marks belong to one exact fingerprint and never survive a key change', async () => {
  const app = client();
  markStorage(app);
  const chip = app.nodes.get('#verification-chip');
  const label = app.nodes.get('#verification-label');
  assert.equal(label.textContent, '0 of 2 keys verified');
  const peer = app.nodes.get('#participant-keys').children[1];
  const [, , button] = peer.children[2].children;
  assert.equal(button.textContent, 'It matches, mark verified');
  await button.emit('click');
  assert.equal(app.run('JSON.stringify([...marks])'), JSON.stringify([['verified:own-key:peer-a', 'ab:'.repeat(31) + 'cd']]));
  assert.equal(label.textContent, '1 of 2 keys verified');
  assert.equal(peer.children[0].children[2].textContent, 'Verified');
  assert.equal(button.textContent, 'Remove verification');
  // The same mark is worthless for any other key, and a blocked peer cannot be marked at all.
  app.run("chats[0].participants[1].local_fingerprint = 'ff:'.repeat(31) + 'ff'; chats[0].participants[1].key_changed = true; selectChat(7);");
  assert.equal(chip.dataset.state, 'changed');
  assert.equal(button.hidden, true);
  await app.run("setPeerVerified('peer-a')");
  assert.equal(app.run("marks.get('verified:own-key:peer-a')"), 'ab:'.repeat(31) + 'cd');
  assert.equal(app.nodes.get('#message-input').disabled, true);
  app.run('chats[0].participants[1].key_changed = false; selectChat(7);');
  assert.equal(peer.children[0].children[2].textContent, 'Not verified');
  // Removing a mark works, and a peer without a checked key offers no control.
  app.run("chats[0].participants[1].local_fingerprint = 'ab:'.repeat(31) + 'cd'; selectChat(7);");
  assert.equal(peer.children[0].children[2].textContent, 'Verified');
  await button.emit('click');
  assert.equal(peer.children[0].children[2].textContent, 'Not verified');
  assert.equal(app.nodes.get('#participant-keys').children[2].children[2].children[2].hidden, true);
  assert.equal(app.nodes.get('#participant-keys').children[0].children.length, 2, 'this device has nothing to verify');
});

test('stored verification marks load with the roster and unreadable storage means not verified', async () => {
  const app = client();
  markStorage(app);
  app.run(`marks.set('verified:own-key:peer-a', 'ab:'.repeat(31) + 'cd');
    marks.set('verified:other-device:peer-b', 'x'); marks.set('verified:own-key:peer-b', { forged: true });
    api = async () => ({ receipt_retention_seconds: 86400, user: { public_id: 'me', public_key: 'own-key' }, chats });
    writeIdentity = async () => {}; observePeerKey = async peer => peer;`);
  await app.run('loadChats()');
  assert.equal(app.run('JSON.stringify([...verifiedPeers])'), JSON.stringify([['peer-a', 'ab:'.repeat(31) + 'cd']]));
  assert.equal(app.nodes.get('#verification-label').textContent, '1 of 2 keys verified');
  app.run("openDatabase = async () => { throw new Error('blocked'); };");
  await app.run('loadChats()');
  assert.equal(app.nodes.get('#verification-label').textContent, '0 of 2 keys verified');
  assert.equal(app.nodes.get('#message-input').disabled, false, 'marks never affect sending');
});

test('a changed key names its owner and opens their fingerprint for comparison', () => {
  const app = client();
  app.run('chats[0].participants[2].key_changed = true; selectChat(7);');
  assert.equal(app.nodes.get('#key-banner').hidden, false);
  assert.match(app.nodes.get('#key-change-warning').textContent, /^<b>Alex<\/b>'s encryption key no longer matches/);
  assert.equal(app.nodes.get('#key-change-warning').children.length, 0);
  const button = app.nodes.get('#compare-fingerprints');
  button.emit('click', { currentTarget: button });
  assert.equal(app.nodes.get('#conversation-details').open, true);
  assert.equal(app.nodes.get('#participant-keys').children[2].open, true);
  app.nodes.get('#close-conversation-details').emit('click');
  assert.equal(app.document.activeElement, button);
});

test('losing the network is shown at once and clears when it returns', () => {
  const app = client();
  app.run('navigator.onLine = false; connectSocket = () => {}; synchronize = async () => {};');
  app.windowEvents.get('offline')();
  assert.equal(app.nodes.get('#connection-label').textContent, 'Offline');
  assert.equal(app.nodes.get('#client-panel').attributes.get('offline'), true);
  app.run('navigator.onLine = true;');
  app.windowEvents.get('online')();
  assert.equal(app.nodes.get('#connection-label').textContent, 'Updates may be delayed');
  assert.equal(app.nodes.get('#client-panel').attributes.get('offline'), false);
});

test('gates offer one path each and unreadable storage never offers a new join', () => {
  const app = client();
  const hidden = id => Boolean(app.nodes.get(id).hidden);
  app.run("identity.token = null; identity.suspendedToken = true; updateIdentityUi();");
  assert.equal(app.nodes.get('#setup-heading').textContent, 'Pick up where you left off.');
  assert.equal(hidden('#activation-form'), true);
  assert.equal(hidden('#reconnect-session'), false);
  app.nodes.get('#use-new-invite').emit('click');
  assert.equal(hidden('#activation-form'), false);
  assert.equal(hidden('#reconnect-session'), true);
  assert.equal(app.document.activeElement, app.nodes.get('#invite-token'));
  app.run('showStartupError(new DeviceStorageError());');
  assert.equal(hidden('#activation-form'), true);
  assert.equal(hidden('#storage-note'), false);
  assert.equal(hidden('#use-new-invite'), true);
  assert.match(app.nodes.get('#setup-lead').textContent, /could not read your saved chat keys/);
  app.run("elements.inviteToken.value = 'A'.repeat(24); setSetupGate('join');");
  assert.equal(app.nodes.get('#invite-token-details').open, false);
  app.nodes.get('#invite-token').emit('invalid');
  assert.equal(app.nodes.get('#invite-token-details').open, true);
});

test('without an open conversation the workspace explains the next step', () => {
  const app = client();
  app.run('selectChat(null);');
  assert.equal(app.nodes.get('#empty-workspace').hidden, false);
  assert.equal(app.nodes.get('#empty-heading').textContent, 'Choose a conversation');
  assert.equal(app.nodes.get('#enter-invite').hidden, true);
  app.run('chats = []; selectChat(null);');
  assert.equal(app.nodes.get('#empty-heading').textContent, 'Nothing here yet.');
  assert.equal(app.nodes.get('#enter-invite').hidden, false);
  assert.match(app.nodes.get('#chat-list').textContent, /No conversations yet/);
});

test('file tiles show only a short plain extension from the sender-provided name', () => {
  const app = client();
  const type = app.run('fileType');
  for (const [name, expected] of [['map.png', 'PNG'], ['archive.tar.gz', 'GZ'], ['README', 'FILE'],
    ['x.<b>', 'FILE'], ['x.\u202egnp', 'FILE'], ['x.toolong', 'FILE'], [undefined, 'FILE']]) {
    assert.equal(type(name), expected, String(name));
  }
});
