# Open work on the contract

This file records the work on the contract itself (`celaut.proto`, `descriptors/`) and in
other repositories that is not done. The work in `src/` to follow the contract is in
`PENDING.md`. The proto is the reference for what is decided: its comments give each rule,
and `REASON.md` gives the reasons. Close an item here when it is done, and remove the file
when no item is open.

## 1. Decisions that are still open

The stone (REASON 2.10, `base` in `descriptors/schemas/REASON.md`). The first version is
`descriptors/documents/stone.descriptor`, written by `contract/scripts/stone.py`: raw bytes, then
facts in protobuf, a stack machine, and programs for protobuf, UTF-8 and BLAKE2b. It is in
`dev`, and no schema names it yet. The work is in issue #703, by its numbers of task.

No item of the stone is open. The closed items of the stone:

- Task 1, the test of the alien. A reader with no context gets only bytes, and must write a
  decoder and the hash from them, and calculate the id of the stone. Attempts 1 and 2
  (PR #708) found the two parts and calculated the id of the stone, but they failed at the
  step from `base = id(stone)` to the bytes of the stone: the stone did not say which bytes
  `stone()` is, and inside a service the reader could not select them. Commit f6311012
  added the facts on the first bytes and the length of `stone()`. Attempts 3 and 4 then
  calculated the id from the bytes alone. Attempt 3 got only the formal (115 382 bytes): all
  1270 facts are true, and it ran the hash program of the stone. Attempt 4 got a complete
  Service (115 693 bytes) with the stone in its bibliography: it found the bytes of the stone
  by the first bytes and the length of `stone()`, and calculated `base`. Both got the same id:
  `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:e87dfc518596a949795946ee8af1733921131a55d8f9e18361639e92187e74dd`.
- Task 2, the second. The stone has the symbol `second`, and the fact
  `means(second(), 9192631770)`: the second is 9 192 631 770 periods of the radiation of
  the transition between the two hyperfine levels of the ground state of caesium 133. The
  word `second` has the meaning of the symbol. The stone gives only the number of periods:
  it cannot teach what an atom or a hyperfine level is.
- Task 3, the words. The stone gives a meaning to a word only if numbers, bits, sequences or
  the machine can define it. The vocabulary is the words of the formals of `descriptors/`,
  without the documents, in their base form (`contract/scripts/stone.py` has the list of
  the words that the stone teaches). The tokens that are names (for example `grpc`,
  `linux`, `utc`, `x`) are not words: rule 3.14 of `descriptors/REASON.md` covers them.
  The stone teaches 141 words of the formals, with the start list of the issue (equal,
  greater, less, sum, difference, product, remainder, first, last, all, none, and, or,
  not, true, false, length, list, bit, byte). To teach them, it has the symbols `gt`,
  `max`, `min`, `sort`, `all` and `none`. The stone cannot teach these words of the
  formals (they name a thing of the world, a person, an act, a time or a part of the
  grammar):

  a, about, above, absent, absolute, accept, access, account, accused, action, activity,
  actor, address, admission, advanced, advertisement, after, afterwards, again, against,
  age, agree, algorithm, alive, allow, allowance, already, also, always, among, amount,
  an, annex, announce, announcement, another, answer, anyone, anything, apart, applet,
  application, apply, architecture, archive, argument, as, ask, asset, assume, at,
  attach, attempt, attest, auth, authentication, authority, auxiliary, availability,
  available, back, bad, balance, bandwidth, be, because, become, before, begin, behave,
  behavior, believe, below, benchmark, bibliography, bidirectional, bill, bind, binding,
  bitstream, blob, block, body, boot, bound, box, branch, broken, buffer, build, bus,
  but, by, call, caller, can, cancel, cannot, canonical, capacity, carry, case, cause,
  certificate, chain, challenge, change, chapter, charge, chat, check, checkpoint,
  checksum, child, choose, chunk, claim, class, clause, client, clock, close, code,
  collection, column, come, comment, commit, common, comparison, compatible, compile,
  compiler, complete, component, compressed, concept, concern, condition, config,
  configuration, configure, confirm, confirmation, conflict, connect, connection,
  console, constant, consume, contain, container, content, context, continue, contract,
  contradict, control, convert, coordination, copy, core, correct, cost, could, cover,
  coverage, cpu, credential, credit, cryptography, cumulative, curve, cut, data,
  database, datagram, dead, death, debit, debt, decide, decision, declare, deep,
  default, define, definition, delegated, delete, depend, dependency, deposit, depth,
  derivation, descendant, describe, description, descriptor, destination, detach,
  detail, device, difficulty, direct, direction, directory, disagree, disk, do,
  document, documentation, domain, down, drive, during, early, effect, either, elapsed,
  else, embedded, enclose, enclosing, end, enforce, enough, environment, epoch, error,
  estimate, event, ever, evidence, examine, example, except, exception, executable,
  executor, exempt, exist, expand, expiry, explain, explicit, exporter, extension,
  extra, fact, factor, fail, failure, family, father, fault, feature, fee, figure, file,
  filesystem, fill, find, finding, fit, fix, flag, follow, for, forbidden, form, format,
  forward, framed, free, from, full, fully, function, gap, gateway, general, genesis,
  get, give, go, good, grace, grant, granularity, group, grow, growth, guard, guest,
  hang, have, head, header, height, here, hibernate, hibernation, hit, hold, hop, host,
  how, human, idempotent, identify, identity, idle, if, ignore, image, implement,
  implementer, imply, in, include, inconsistent, incorrect, info, inform, informative,
  initial, inline, inside, instance, interface, into, issue, it, its, itself, january,
  join, judge, keep, kernel, kill, kind, know, knowledge, late, latency, launch, layer,
  layout, leap, learn, leave, ledger, leftover, let, level, life, lifetime, limit, link,
  live, loader, local, location, locator, lock, logical, long, look, lookup, loop, lose,
  magic, main, maintenance, major, make, manifest, manual, many, map, mark, match,
  matter, may, mean, measure, meet, member, meter, method, minor, mode, model, modify,
  monetary, move, movement, much, must, name, naming, native, necessary, need, nested,
  network, never, new, nobody, node, nonce, nor, normally, notice, now, null, object,
  objective, observe, occur, of, off, offer, ok, old, on, once, only, open, operating,
  operation, operator, opinion, option, optional, origin, other, otherwise, out,
  outside, over, overcharged, own, owner, pack, package, page, parameter, parent, parse,
  partial, party, pass, past, path, pathname, pause, pay, payable, payee, payer,
  payload, payment, peer, period, person, physical, pin, place, placement, plain, point,
  polarity, policy, port, preference, presence, present, price, process, processor,
  promise, proof, property, propose, prose, protocol, prove, pseudocode, public,
  publish, publisher, pure, put, quantity, query, quota, quote, raise, ram, random,
  rate, raw, reach, reachable, read, readable, reader, ready, real, reason, receipt,
  receive, receiver, reclaim, record, recursion, reduce, ref, reference, refund,
  refusal, refuse, register, registry, reject, relative, relay, release, remaining,
  remove, replace, replaceable, report, reputation, request, require, requirement,
  reserve, resize, resolve, resource, response, rest, restart, result, resume,
  retention, return, risk, role, root, row, rule, salt, satisfiable, satoshi, say,
  scale, scarce, scarcity, schedule, schema, scheme, scope, score, script, section, see,
  segment, segregated, select, selection, self, send, sender, sense, separate,
  separator, serialization, serialize, series, service, session, set, setting, shape,
  share, short, show, sibling, side, sign, signal, signature, signer, since, singular,
  skip, slot, slow, so, software, solution, source, space, span, speak, spec, special,
  specification, spend, stable, start, statement, static, statistic, status, stay,
  still, stream, subdirectory, subscription, subset, succeed, such, sufficient, supply,
  support, sure, symbolic, synonym, system, table, tag, take, target, teach, tell,
  template, term, test, than, that, the, then, there, they, thing, this, threshold,
  through, tick, time, timestamp, to, together, toggle, token, too, tool, traffic,
  trailer, trait, transaction, transport, travel, tree, trust, try, tunnel, type,
  unannounced, under, understand, unit, unknown, unless, unlike, unlock, unreachable,
  unspent, until, unused, up, ups, uptime, use, usually, valid, variable, variant,
  vendor, verb, verifier, verify, version, virtual, volume, wait, wake, want, way,
  weigh, weight, what, when, where, whether, which, while, whoever, whole, whose, why,
  width, window, wipe, wire, with, withdrawal, without, witness, word, work, workload,
  write, writer, wrong, yet, zone.

  The stone cannot teach what an atom or a hyperfine level is (task 2): it gives the
  second only as a number of periods.

  Numbers can define these words, but the stone has no symbol or value for them: it has
  no negative number, no fraction, and no interval. They stay out of this version:

  between, big, double, endian, exclusive, finite, fixed, float, hundredth, inclusive,
  little, millionth, negative, percentile, proportion, range, ratio, repeat, reverse,
  round, scalar, significant, top, unique, unlimited, within.
- Task 4, the documents in a natural language outside ASD-STE100. They stay as they are, with
  their exact bytes. The later civilization reads them, and the alien does not (rule 3.13 of
  `descriptors/REASON.md`).
- Task 5, the key `prose-language`. It stays a key of the schema
  (`descriptors/schemas/REASON.md`).
- Task 6, the decisions of the first version. They stay:
  - In a program, an arithmetic symbol with no arguments is the instruction (for example
    `add()`). In the facts, the numbers have no limit. The machine works modulo 2^64.
  - `decode` gives only the top level of a message: for a field of wire type 2, the
    position and the length. `part` gives the bytes. A reader decodes a nested message
    with `decode` again, on its part.
  - No mark shows the end of part 1 and the start of part 2. A mark is added only if the
    test of the alien (task 1) fails at that step; then the failure is recorded here.
  - The size stays at about 110 KB. The limit is 131 072 bytes (128 KiB): a larger stone
    needs a new decision.
- Task 7, the license. The stone has no license. Its prose says so.

The synonyms and the subsets of descriptors are settled
(REASON 2.5 and 2.11, `opinion_types/descriptor-synonym` and `opinion_types/descriptor-subset`):

- A document has no type of claim of its own. A new version of a document is a synonym
  only for the parts that a formal uses, and a publisher gives a negative opinion against
  a claim that is too wide.
- A subset is a claim of the opinion type `descriptor-subset`, with a direction.
- The contract has no service for a pair of formals. The claims by opinion cover the case.
- A claim that many publishers reject is a decision of each party. The contract fixes no
  threshold.
- A claim on Ergo goes in mode `inline` if it fits (about 28 pairs of a derivation) and
  in mode `id` if not (`contracts/reputation/REASON.md`).

## 2. The descriptors to write

The rules are in `contract/descriptors/REASON.md` and in the `REASON.md` of each folder.
The list of the descriptors that nodo needs, with where nodo implements each one
today, is the second part of `contract/descriptors/INDEX.md`. It is the work for the
agents that write the descriptors.

These descriptors do not pass the test of the probe yet (REASON 2.10, rule 3.11 of
`contract/descriptors/REASON.md`), or name a document that names a document that is not
in the bibliography (rule 3.13):

- **How to read the configuration space of PCI** (`concepts/pci-function-id`). The
  document `linux-6.12-pci-regs` gives the offsets and the sizes of the registers (for
  example `PCI_VENDOR_ID` at 0x00, 16 bits), but not how a processor reads the
  configuration space of a function. The PCI Local Bus Specification and the PCI Express
  Base Specification of PCI-SIG define it, and PCI-SIG gives them only to its members.
- **The benchmarks on other instruction sets** (`quantities/benchmarks/`). The static
  BusyBox of the formals exists for the instruction sets of `concepts/x86-64-v1` (amd64)
  and `concepts/armv8.0-a` (arm64) only. For another instruction set the benchmark is not
  defined.
- **The rest of the names in the formals of the ledgers** (`ledgers/`). The key
  `consensus` now names the concepts `bitcoin-proof-of-work` and `ergo-proof-of-work`.
  The keys `chain` (`ergo`, `bitcoin`), `network` (`mainnet`), `model`, `script` and
  `asset.token` still name a thing and do not define it (rule 3.14): `chain` must be the
  id of the first block, and the others need a document or a concept.
- **The names that a document gives with no document in the bibliography** (rule 3.13):
  - `rfc-9112`, sections 1.2 to 6, names [RFC2045] and [RFC5322] (one time each, for
    the forms of a message that a node does not use).
  - `rfc-8259`, section 6, names [IEEE754]. IEEE sells it: there is no public copy.
  - `openapi-3.0.2` names JSON Schema, CommonMark and RFC 3986, and `yaml-1.2.2` names
    Unicode and other documents. They are documents of the second level: the formal of
    `ergo-rest` names only the documents of the first level.
  - `linux-6.12-psci-binding` names the PSCI specification of Arm (DEN 0022).
  - `linux-6.12-x86-zero-page` names `asm/bootparam.h` (the struct boot_params). The
    formal of `linux-kernel-image-x86-64` uses only the table of offsets of
    `zero-page.rst`.
  - Linux on AArch64 reads the address of the initial RAM disk from the properties
    `linux,initrd-start` and `linux,initrd-end` of the node /chosen. The Devicetree
    Specification v0.4 does not define them, and no document of the bibliography does.
- **The format of the file of a document.** The reader of the future knows the natural
  language of a document (rule 3.11), but the documents are also files of a format: PDF
  (the manuals, the man pages, USB, ITU, the Devicetree Specification), HTML (POSIX,
  virtio, YAML), a tar archive with bzip2 (the source of BusyBox), ELF programs
  (BusyBox), YAML, Markdown, reStructuredText and C headers.
- **The reputation protocol on Ergo** (`contracts/reputation/ergo-reputation-proof`).
  Its formal uses terms of Ergo (ErgoTree, `Coll[Byte]`, propositionBytes, register,
  nanoERG) and of secp256k1 (SEC compressed form), with no document in the
  bibliography. The ledger `ergo-mainnet` and the payment protocol `ergo-p2pk` have the
  same gap of terms.

## 3. Work on the `.proto` files before the freeze

- Before the freeze, check again that each comment added to the `.proto` files after
  the move of the reasons to `contract/REASON.md` follows REASON 5.4. Use the same test
  ("if this sentence changes, can two parties act in two ways?"), and the same check:
  the descriptor set compiled with `--include_imports` and without
  `--include_source_info` (`celaut.proto`, `extensions/observe.proto`,
  `extensions/chat.proto`) must be equal byte for byte (`cmp`) before and after the
  change. Without `--include_imports`, the set does not hold `buffer.proto`. The commit
  that grouped the messages by topic changed the order of the messages in the file, so the
  set differs from the older ones: compare from that commit on, and not with an older one.
- Review the comments of the `Gateway` service again. They are long, and each one holds
  rules, but some may be shorter.
- The comments that are detached (`NAMES` and "The life of an instance") are a part of
  the schema, and the prose of `celaut-gateway` holds them. The banners of the sections
  are in the schema too, but in no descriptor. Decide if each one can be the comment of
  a message.

## 4. Work in other repositories

Each item must be done before the code of nodo follows the contract.

- **The tool of the benchmark service** (celaut-basics, the service honesty-verifier, before
  demo-service). It measures with the busybox of a container image. It must use the static
  BusyBox that the benchmarks name (the release `guest-kernel`, pinned in
  `bash/guest-kernel/SHA256SUMS.pinned`), so that the formal and the service measure with
  the same program. This is a separate pull request.
- **The contract `reputation_proof.es`** in
  `github.com/reputation-systems/reputation-system`. It replaces the old contract: the
  protocol `contracts/reputation/ergo-reputation-proof` describes only the
  contract of the script. The script has no check of the opinion type and no data input. R4 is the
  digest of the formal of the opinion type. R6 is a pair (locked, id). R9 is the
  content or its digest. A locked box keeps R8 too. The script and its ErgoTree are in
  the protocol (compiled with `@fleet-sdk/compiler` 0.12.0, option `version: 1`; the
  same setup gives back the ErgoTree of the old contract, byte for byte). A test with
  `@fleet-sdk/mock-chain` passes 26 cases: the owner path, the locked box (R4, R5, R6,
  R8, R9 and the amount of tokens), the public top-up, and a box with R6 as a Boolean.
  The script is not reviewed by the authors of reputation-systems and it is not
  deployed. Put the script and the test in that repository, and have them review it.
  A node does not write boxes of the protocol until the authors accept the script.
- **The web application and the source application of reputation-systems** must follow
  the layout of the contract: R4 as the digest of the formal of the opinion type, and R6 as a pair
  of Booleans. Each type of these applications that goes on the ledger (for example
  FILE_SOURCE) needs a descriptor, because R4 is the digest of its formal.
- **The encoding of R5 in reputation-systems.** The web application encodes the object
  of an opinion with `hexOrUtf8ToBytes`: the bytes of base 16 digits if the text looks
  like them, else UTF-8. So two objects can have the same R5. The protocol
  `contracts/reputation/ergo-reputation-proof` says that R5 holds the bytes of the
  object with no change. Issue: reputation-systems/reputation-system#19
  (https://github.com/reputation-systems/reputation-system/issues/19).
