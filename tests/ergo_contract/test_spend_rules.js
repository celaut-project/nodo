const { tree: compiled } = require('./common');
const { MockChain } = require('@fleet-sdk/mock-chain');
const { OutputBuilder, SAFE_MIN_BOX_VALUE, RECOMMENDED_MIN_FEE_VALUE, TransactionBuilder } = require('@fleet-sdk/core');
const { SByte, SColl, SBool, SPair } = require('@fleet-sdk/serializer');
const { blake2b256 } = require('@fleet-sdk/crypto');

const hex = (b) => Buffer.from(b).toString('hex');
const unhex = (h) => Uint8Array.from(Buffer.from(h, 'hex'));
const tree = { toHex: () => Buffer.from(compiled.bytes).toString('hex') };
const TOKEN = hex(blake2b256(Buffer.from('proof-token')));
const R4 = SColl(SByte, blake2b256(Buffer.from('formal'))).toHex();
// R6 = (locked, (object_digest, content_digest)): the second argument is the mode of R9.
const pair = (locked, id, objectDigest = false) =>
  SPair(SBool(locked), SPair(SBool(objectDigest), SBool(id))).toHex();
const bool = (b) => SBool(b).toHex();
const bytes = (s) => SColl(SByte, Buffer.from(s)).toHex();

let pass = 0, fail = 0;
function check(name, got, want) {
  const ok = got === want;
  ok ? pass++ : fail++;
  console.log((ok ? 'ok   ' : 'FAIL ') + name + ' -> ' + got + (ok ? '' : ' (expected ' + want + ')'));
}

function setup(regs) {
  const chain = new MockChain({ height: 800_000 });
  const owner = chain.newParty('Owner');
  owner.addBalance({ nanoergs: 10_000_000n });
  const proof = chain.addParty(tree.toHex(), 'Proof');
  const r7 = SColl(SByte, unhex(owner.address.ergoTree)).toHex();
  const r = { R4, R5: bytes('object'), R6: pair(false, false), R7: r7, R8: bool(false), R9: bytes('content'), ...regs };
  proof.addUTxOs({ creationHeight: chain.height, ergoTree: tree.toHex(), value: SAFE_MIN_BOX_VALUE,
    assets: [{ tokenId: TOKEN, amount: 1000n }], additionalRegisters: r });
  return { chain, owner, proof, box: proof.utxos.toArray()[0], r };
}

// spend the box as `signer`; outputs: a list of register overrides (each output gets amount split)
function run(ctx, signer, outs) {
  const outputs = outs.map(o => new OutputBuilder(SAFE_MIN_BOX_VALUE, ctx.proof.address)
    .addTokens([{ tokenId: TOKEN, amount: o.amount.toString() }])
    .setAdditionalRegisters({ ...ctx.r, ...o.regs }));
  const tx = new TransactionBuilder(ctx.chain.height)
    .from([ctx.box, ...signer.utxos.toArray()]).to(outputs)
    .sendChangeTo(signer.address).payFee(RECOMMENDED_MIN_FEE_VALUE).build();
  return ctx.chain.execute(tx, { signers: [signer], throw: false });
}

// --- unlocked box: owner can change object, polarity, content, mode
let c = setup({});
check('unlocked: owner changes R5, R8, R9 and R6 mode', run(c, c.owner, [
  { amount: 300, regs: { R5: bytes('other'), R8: bool(true), R9: bytes('new'), R6: pair(false, true) } },
  { amount: 700, regs: {} }]), true);

// --- not the owner
c = setup({});
const attacker = c.chain.newParty('Attacker'); attacker.addBalance({ nanoergs: 10_000_000n });
check('unlocked: non-owner cannot spend', run(c, attacker, [{ amount: 1000, regs: { R5: bytes('hacked') } }]), false);

// --- locked box, inline mode
for (const id of [false, true]) {
  const L = { R6: pair(true, id), R8: bool(false) };
  c = setup(L);
  check(`locked(id=${id}): owner re-makes identical box`, run(c, c.owner, [{ amount: 1000, regs: {} }]), true);
  c = setup(L);
  check(`locked(id=${id}): cannot split the weight (a locked box keeps all its tokens in one identical box)`, run(c, c.owner, [{ amount: 300, regs: {} }, { amount: 700, regs: { R5: bytes('x') } }]), false);
  c = setup(L);
  check(`locked(id=${id}): cannot flip polarity R8`, run(c, c.owner, [{ amount: 1000, regs: { R8: bool(true) } }]), false);
  c = setup(L);
  check(`locked(id=${id}): cannot unlock`, run(c, c.owner, [{ amount: 1000, regs: { R6: pair(false, id) } }]), false);
  c = setup(L);
  check(`locked(id=${id}): cannot change the mode of R5`, run(c, c.owner, [{ amount: 1000, regs: { R6: pair(true, id, true) } }]), false);
  check(`locked(id=${id}): cannot change mode`, run(c, c.owner, [{ amount: 1000, regs: { R6: pair(true, !id) } }]), false);
  c = setup(L);
  check(`locked(id=${id}): cannot change R9`, run(c, c.owner, [{ amount: 1000, regs: { R9: bytes('changed') } }]), false);
  c = setup(L);
  check(`locked(id=${id}): cannot change R4`, run(c, c.owner, [{ amount: 1000, regs: { R4: SColl(SByte, blake2b256(Buffer.from('other'))).toHex() } }]), false);
  c = setup(L);
  check(`locked(id=${id}): cannot change R5`, run(c, c.owner, [{ amount: 1000, regs: { R5: bytes('x') } }]), false);
  c = setup(L);
  check(`locked(id=${id}): cannot lower the token amount`, run(c, c.owner, [{ amount: 900, regs: {} }]), false);
}

// --- public top-up, locked or not
for (const locked of [false, true]) {
  c = setup({ R6: pair(locked, false) });
  const sam = c.chain.newParty('Sam'); sam.addBalance({ nanoergs: 2_000_000n + RECOMMENDED_MIN_FEE_VALUE });
  const out = new OutputBuilder(c.box.value + 1_000_000n, c.proof.address).addTokens(c.box.assets).setAdditionalRegisters(c.box.additionalRegisters);
  const tx = new TransactionBuilder(c.chain.height).from([c.box, ...sam.utxos.toArray()]).to(out).sendChangeTo(sam.address).payFee(RECOMMENDED_MIN_FEE_VALUE).build();
  check(`top-up by anyone (locked=${locked})`, c.chain.execute(tx, { signers: [sam], throw: false }), true);
  // top-up that changes R8 must fail
  c = setup({ R6: pair(locked, false) });
  const sam2 = c.chain.newParty('Sam2'); sam2.addBalance({ nanoergs: 2_000_000n + RECOMMENDED_MIN_FEE_VALUE });
  const out2 = new OutputBuilder(c.box.value + 1_000_000n, c.proof.address).addTokens(c.box.assets).setAdditionalRegisters({ ...c.box.additionalRegisters, R8: bool(true) });
  const tx2 = new TransactionBuilder(c.chain.height).from([c.box, ...sam2.utxos.toArray()]).to(out2).sendChangeTo(sam2.address).payFee(RECOMMENDED_MIN_FEE_VALUE).build();
  check(`top-up by anyone cannot change R8 (locked=${locked})`, c.chain.execute(tx2, { signers: [sam2], throw: false }), false);
}

// --- a box whose R6 is a plain Boolean (R6 as in an older contract) cannot be spent by the owner
c = setup({ R6: bool(false) });
check('R6 as a plain Boolean: owner cannot spend', run(c, c.owner, [{ amount: 1000, regs: { R6: bool(false) } }]), false);

// --- owner cannot take proof tokens out of the contract
c = setup({});
{
  const out = new OutputBuilder(SAFE_MIN_BOX_VALUE, c.owner.address).addTokens([{ tokenId: TOKEN, amount: 1000n }]);
  const tx = new TransactionBuilder(c.chain.height).from([c.box, ...c.owner.utxos.toArray()]).to(out).sendChangeTo(c.owner.address).payFee(RECOMMENDED_MIN_FEE_VALUE).build();
  check('owner cannot move the proof token to another address', c.chain.execute(tx, { signers: [c.owner], throw: false }), false);
}
// --- more than one box of a proof in one transaction
const fee = RECOMMENDED_MIN_FEE_VALUE;
// one more box of the proof of `ctx`, next to the first one
function addBox(ctx, regs = {}, value = SAFE_MIN_BOX_VALUE) {
  ctx.proof.addUTxOs({ creationHeight: ctx.chain.height, ergoTree: tree.toHex(), value,
    assets: [{ tokenId: TOKEN, amount: 1000n }], additionalRegisters: { ...ctx.r, ...regs } });
  return ctx.proof.utxos.toArray();
}
// spend exactly `boxes` (and the ERG of `signer`) into `outputs`
function send(ctx, signer, boxes, outputs) {
  const tx = new TransactionBuilder(ctx.chain.height).from([...boxes, ...signer.utxos.toArray()])
    .configureSelector((selector) => selector.ensureInclusion(() => true))
    .to(outputs).sendChangeTo(signer.address).payFee(fee).build();
  return ctx.chain.execute(tx, { signers: [signer], throw: false });
}
const proofBox = (ctx, amount, regs = {}, value = SAFE_MIN_BOX_VALUE) =>
  new OutputBuilder(value, ctx.proof.address).addTokens([{ tokenId: TOKEN, amount: amount.toString() }])
    .setAdditionalRegisters({ ...ctx.r, ...regs });
const stranger = (ctx) => { const p = ctx.chain.newParty('Stranger'); p.addBalance({ nanoergs: 10_000_000n }); return p; };

c = setup({});
check('top-up path: a stranger cannot merge two identical boxes and keep the rest',
  send(c, stranger(c), addBox(c), [proofBox(c, 1000)]), false);
for (const locked of [false, true]) {
  c = setup({ R6: pair(locked, false) });
  check(`top-up path: one successor cannot stand for two identical boxes (locked=${locked})`,
    send(c, stranger(c), addBox(c), [proofBox(c, 1000, {}, 2n * SAFE_MIN_BOX_VALUE)]), false);
}

c = setup({ R6: pair(true, false) });
check('locked: one output cannot stand for two identical locked boxes',
  send(c, c.owner, addBox(c), [proofBox(c, 1000), proofBox(c, 1000, { R6: pair(false, false), R5: bytes('free') })]), false);
c = setup({ R6: pair(true, false) });
check('locked: owner can merge two identical locked boxes that keep the total',
  send(c, c.owner, addBox(c), [proofBox(c, 2000, {}, 2n * SAFE_MIN_BOX_VALUE)]), true);
c = setup({ R6: pair(true, false) });
check('locked: owner can re-make two identical locked boxes',
  send(c, c.owner, addBox(c), [proofBox(c, 1000), proofBox(c, 1000)]), true);

// a box without R8 and R9 holds ERG of the proof, which the owner must not take back
function bareBox() {
  const chain = new MockChain({ height: 800_000 });
  const owner = chain.newParty('Owner');
  owner.addBalance({ nanoergs: 10_000_000n });
  const proof = chain.addParty(tree.toHex(), 'Proof');
  const r = { R4, R5: bytes('object'), R6: pair(false, false), R7: SColl(SByte, unhex(owner.address.ergoTree)).toHex() };
  proof.addUTxOs({ creationHeight: chain.height, ergoTree: tree.toHex(), value: 100_000_000n,
    assets: [{ tokenId: TOKEN, amount: 1n }], additionalRegisters: r });
  return { chain, owner, proof, r };
}
c = bareBox();
check('owner cannot take the ERG of a box without R8', send(c, c.owner, c.proof.utxos.toArray(),
  [new OutputBuilder(SAFE_MIN_BOX_VALUE, c.owner.address).addTokens([{ tokenId: TOKEN, amount: '1' }])]), false);
c = bareBox();
check('owner can keep that ERG in a box of the proof',
  send(c, c.owner, c.proof.utxos.toArray(), [proofBox(c, 1, {}, 100_000_000n)]), true);

console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
