import assert from "node:assert/strict";
import test from "node:test";
import {
  acceptAll, createApplicationMessage, createCommit, createGroup, decodeGroupState,
  defaultCapabilities, defaultLifetime, emptyPskIndex, encodeGroupState, generateKeyPackage,
  getCiphersuiteFromName, getCiphersuiteImpl, joinGroup, processMessage, processPrivateMessage,
  zeroOutUint8Array,
} from "ts-mls";

const bytes = value => new TextEncoder().encode(value);
const suite = await getCiphersuiteImpl(getCiphersuiteFromName("MLS_128_DHKEMP256_AES128GCM_SHA256_P256"));

function restore(snapshot, config) {
  return { ...decodeGroupState(snapshot.slice(), 0)[0], clientConfig: config };
}

for (const size of [2, 3]) {
  test(`${size} offline members, delayed attachment, crash retry and old-epoch eviction`, async () => {
    const packages = await Promise.all(Array.from({ length: size }, (_, i) =>
      generateKeyPackage({ credentialType: "basic", identity: bytes("synthetic-" + i) },
        defaultCapabilities(), defaultLifetime, [], suite)));
    const [owner, ...others] = packages;
    let sender = await createGroup(bytes("disposable-room"), owner.publicPackage, owner.privatePackage, [], suite);
    const added = await createCommit({ state: sender, cipherSuite: suite }, {
      extraProposals: others.map(member => ({ proposalType: "add", add: { keyPackage: member.publicPackage } })),
    });
    sender = added.newState;
    added.consumed.forEach(zeroOutUint8Array);
    const config = { ...sender.clientConfig, keyRetentionConfig: {
      ...sender.clientConfig.keyRetentionConfig, retainKeysForEpochs: 1,
    } };
    let members = await Promise.all(others.map(member => joinGroup(added.welcome, member.publicPackage,
      member.privatePackage, emptyPskIndex, suite, sender.ratchetTree, undefined, config)));
    const attachment = await createApplicationMessage(sender, bytes("delayed attachment"), suite);
    const text = await createApplicationMessage(attachment.newState, bytes("card"), suite);
    sender = text.newState;
    for (const result of [attachment, text]) result.consumed.forEach(zeroOutUint8Array);

    for (let i = 0; i < members.length; i++) {
      const checkpoint = encodeGroupState(members[i]);
      // A crash before persisting the receipt leaves the original state able to retry.
      for (let attempt = 0; attempt < 2; attempt++) {
        const received = await processPrivateMessage(restore(checkpoint, config), text.privateMessage, emptyPskIndex, suite);
        assert.deepEqual(received.message, bytes("card"));
        members[i] = received.newState;
        received.consumed.forEach(zeroOutUint8Array);
      }
      checkpoint.fill(0);
      await assert.rejects(processPrivateMessage(members[i], text.privateMessage, emptyPskIndex, suite));
    }

    for (let epoch = 0; epoch < 2; epoch++) {
      const update = await createCommit({ state: sender, cipherSuite: suite });
      sender = update.newState;
      update.consumed.forEach(zeroOutUint8Array);
      for (let i = 0; i < members.length; i++) {
        const changed = await processMessage(update.commit, members[i], emptyPskIndex, acceptAll, suite);
        members[i] = changed.newState;
        changed.consumed.forEach(zeroOutUint8Array);
        if (epoch === 0) {
          const delayed = await processPrivateMessage(members[i], attachment.privateMessage, emptyPskIndex, suite);
          assert.deepEqual(delayed.message, bytes("delayed attachment"));
          members[i] = delayed.newState;
          delayed.consumed.forEach(zeroOutUint8Array);
        }
      }
    }
    for (const member of members) {
      // Even an independent reader of the current serialized state lacks the old epoch entry.
      const recovered = restore(encodeGroupState(member), config);
      assert.equal(recovered.historicalReceiverData.has(text.privateMessage.epoch), false);
      await assert.rejects(processPrivateMessage(recovered, text.privateMessage, emptyPskIndex, suite));
      const current = await createApplicationMessage(sender, bytes("current epoch"), suite);
      const received = await processPrivateMessage(recovered, current.privateMessage, emptyPskIndex, suite);
      assert.deepEqual(received.message, bytes("current epoch"));
      sender = current.newState;
      current.consumed.forEach(zeroOutUint8Array);
      received.consumed.forEach(zeroOutUint8Array);
    }
  });
}
