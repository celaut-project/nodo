# Index of the descriptors

This file has two parts. The first part lists the descriptor files that exist. It is
generated: do not edit it. The second part lists the descriptors that nodo needs and
that have no file yet.

## 1. The descriptors that exist

<!-- BEGIN GENERATED: python -m src.utils.descriptor_file -->

The id is `<type>:<digest>` of the formal (REASON 6.3), with blake2b-256: the
algorithm that nodo uses. Another algorithm gives other ids for the same bytes.
The id is a tool for the files of this folder. It is not on the wire: a `ref` in an
artifact is an index into its bibliography, and the bibliography holds the documents.

| File | Tags | Id |
| --- | --- | --- |
| [`architectures/linux-amd64.descriptor`](architectures/linux-amd64.descriptor) | linux-amd64, linux/amd64, amd64, x86_64 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:dda73bf3fbc2dbc3282aac9f7984e508508c19f6295f37bb4c147564b04b7a53` |
| [`architectures/linux-arm64-any-page.descriptor`](architectures/linux-arm64-any-page.descriptor) | linux-arm64-any-page, linux/arm64 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:2c7f6abd59b7dd73a1fb123fdb1db509242c7e01a49a5078abe453afbefe9364` |
| [`architectures/linux-arm64.descriptor`](architectures/linux-arm64.descriptor) | linux-arm64, linux/arm64, arm64, aarch64 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:1679844b37116c57176a6d609dc5a88aa1b5012105a0729687b2abd98dfe40b7` |
| [`balance_movements/build.descriptor`](balance_movements/build.descriptor) | build | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:81f1be209e028b774cd9bd65137a8e2899c2a41f3e348291a3fb083a614ad91e` |
| [`balance_movements/child-bound.descriptor`](balance_movements/child-bound.descriptor) | child-bound, child bound | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:579dfa3695d8774d8b1f2323a5e081d524e79c163a2d4243309e3aed4e114318` |
| [`balance_movements/child-start.descriptor`](balance_movements/child-start.descriptor) | child-start, child start | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:196bb72aea3fe9ef29cc41151f9a40e17a747c71b653f61ea799ddf5321dab6b` |
| [`balance_movements/credit.descriptor`](balance_movements/credit.descriptor) | credit | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:7f5241f0fcf7e1d4e5b7a350a4673c65ce2f5185037ef125b302cd73ca039464` |
| [`balance_movements/debit.descriptor`](balance_movements/debit.descriptor) | debit | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:7c09369d5bc74063e00246593f7f55bf7c67a488e280e461fbeff281e010421d` |
| [`balance_movements/deposit.descriptor`](balance_movements/deposit.descriptor) | deposit | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:4d8d44a68cfb4a64d055c18fc3236360e9444d4c15fe63cd324bcdb11f7520c6` |
| [`balance_movements/hibernate.descriptor`](balance_movements/hibernate.descriptor) | hibernate | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:a7d072c69d5bea1492a7c67151ccf7dc81556024a75334807fd1af3a869eeda8` |
| [`balance_movements/maintenance.descriptor`](balance_movements/maintenance.descriptor) | maintenance | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:208deec054bba6fec7573cecc076d69b973d583c13b433fa1bcb82a559e2d940` |
| [`balance_movements/refund.descriptor`](balance_movements/refund.descriptor) | refund | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:ddd4d12090011ba1528a5723d79acf124a4627d4de84fa94c7fb0b2d01b1a4d4` |
| [`balance_movements/resource-change.descriptor`](balance_movements/resource-change.descriptor) | resource-change, resource change | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:9161ee854f8e3c74c65dff76a56f7043bc853b0e9cbd871ea33e115cdeb53ea5` |
| [`balance_movements/start.descriptor`](balance_movements/start.descriptor) | start | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:10552f9ba109f1fce3ab7f4184873018d52dbb3802034481a75a148f11a715b3` |
| [`balance_movements/statement-query.descriptor`](balance_movements/statement-query.descriptor) | statement-query, statement query | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:fb5adf65460ee211a5017edf9787ea85ad28ac890c1d4a5f88066be0bd8fd689` |
| [`balance_movements/stop.descriptor`](balance_movements/stop.descriptor) | stop | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:73bb113e982d7cbbbd7899a3e2d33edff122e99f11934409c2f0e5e08e9eab13` |
| [`balance_movements/top-up.descriptor`](balance_movements/top-up.descriptor) | top-up, top up | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:f738295b6f25d87ba2f5be13d134905b2f50dfef1f8b02c43e3ebb31eb08049c` |
| [`balance_movements/tunnel.descriptor`](balance_movements/tunnel.descriptor) | tunnel | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:34c1a151a1b78328374410edfb0d88fbdb357f48a01c23ba0258b5f315f8d1d1` |
| [`balance_movements/wake.descriptor`](balance_movements/wake.descriptor) | wake | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:652a2be5e967ff0b52c55926619a749466f0e13491b1a9297c219cdc63ebfcaa` |
| [`balance_movements/withdrawal.descriptor`](balance_movements/withdrawal.descriptor) | withdrawal | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:775a78ad11c9b6c5792309541e982d220a212067efb9be878517354557c63f01` |
| [`classes/architecture.descriptor`](classes/architecture.descriptor) | architecture, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:1c0810e06ad3fbaafab78e4ab7d83822aa6bd7ef76b02f5e414b48d67302f5fb` |
| [`classes/benchmark.descriptor`](classes/benchmark.descriptor) | benchmark, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:76baecb23ed30cb5c44c519cc7e55cdebbcc4dd8ee06a5e60d00f269e005351f` |
| [`classes/concept.descriptor`](classes/concept.descriptor) | concept, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:c6973ec03bf64cc4b2c4d6d42aa84efc1075c7c64a68ffd140cc83bf37b8a1bd` |
| [`classes/condition.descriptor`](classes/condition.descriptor) | condition, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:980e7183719daec729b90fb13024164bd64a9a34a18941a39afab764bea734dd` |
| [`classes/domain.descriptor`](classes/domain.descriptor) | domain, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:74d51c16f8b334e1d17316d7777b0f9c9b5faec8bd730a7cec5164af747abb77` |
| [`classes/fact.descriptor`](classes/fact.descriptor) | fact, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:e67a3666ef2ced2874c10e3f073102d7cd8f93c87e7f51f882cbe63df9f47702` |
| [`classes/fault-reason.descriptor`](classes/fault-reason.descriptor) | fault-reason, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:ce56803f8db5751601648948418cbe9740f42b491c765f57b741702f114df7b9` |
| [`classes/format.descriptor`](classes/format.descriptor) | format, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:c69c6a4bc8d908998784aae39ade2b5160cdc88785f476ce4a14b6f1b6613b05` |
| [`classes/layer.descriptor`](classes/layer.descriptor) | layer, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:06d063a9b3ff8992c8760276a4f9922160c7d850d9b25ca1856630c71e9df20a` |
| [`classes/ledger.descriptor`](classes/ledger.descriptor) | ledger, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:0c1e5b8c436ae3116d9dd11d358bb9991b4e101090b2d2c37be5d1456de500e8` |
| [`classes/lexicon.descriptor`](classes/lexicon.descriptor) | lexicon, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:930271286a7a04844f4068ee550c90bcc62fd4092c8f4780dd7fa6f2aad656e6` |
| [`classes/limit.descriptor`](classes/limit.descriptor) | limit, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:e229503c3f5a22aff4e4a7d76e11df8a9ea8406b452fa9124c3a278f045fa7a3` |
| [`classes/movement-kind.descriptor`](classes/movement-kind.descriptor) | movement-kind, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:09181fd62a43cf65f502139f8dee0a4de9485dd4ebf1b1c6f1172b1230c82be2` |
| [`classes/opinion-type.descriptor`](classes/opinion-type.descriptor) | opinion-type, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:69c3332d2558175221fef72483d9ab0e70478bd32e2f37fbb2554bc50b9b449e` |
| [`classes/payment-protocol.descriptor`](classes/payment-protocol.descriptor) | payment-protocol, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:c0a1403b1482afbdfddd02511b6ea54a37d8748b7dc4f01e9fa0fc808e0aee8b` |
| [`classes/promise.descriptor`](classes/promise.descriptor) | promise, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:cd92a827080aaad0f2ac60eeb6f7fe8e1c5fad93702de511fef008dcdb5dba07` |
| [`classes/proof-of-work.descriptor`](classes/proof-of-work.descriptor) | proof-of-work, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:27fe43334c6de7770b50b1137bb22ef22bdabb69e2da6a6fd865d8aa44536cdd` |
| [`classes/rate.descriptor`](classes/rate.descriptor) | rate, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:5ec16ed928c1debc96879b31b133c44f12c2eec6e11e519814f00861c025be97` |
| [`classes/reputation-protocol.descriptor`](classes/reputation-protocol.descriptor) | reputation-protocol, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:0251865501bb2e65660a27c7c5a868d35bfd101d2d1b1abdab2bb5e656dd11f5` |
| [`classes/resource.descriptor`](classes/resource.descriptor) | resource, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:b5df18ef4628dd9b9d37ebdab5a48c6c91315a191138c00629d1464ad60eab1d` |
| [`classes/schema.descriptor`](classes/schema.descriptor) | schema, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:0e15eeab2134fc099d66596e5928ab045e1629c1a6153ac67a29108bed3f7914` |
| [`classes/setting.descriptor`](classes/setting.descriptor) | setting, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:ff6136586cf30ca528c308b68cf71bd80c7f08a1e5991904c5df3d820e5ec023` |
| [`classes/signature-scheme.descriptor`](classes/signature-scheme.descriptor) | signature-scheme, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:083e9b64c4528d49582cdd1d4753628d7774efd8068b58cc695459b602880c93` |
| [`classes/source.descriptor`](classes/source.descriptor) | source, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:dbe4c26c4007e686157c35126373f4e27c50c075981c2f78b1be7aa9434d2a39` |
| [`concepts/armv8.0-a.descriptor`](concepts/armv8.0-a.descriptor) | armv8.0-a, aarch64-baseline | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:3f90542a8f4c09cdf8da9f75eebe5b6d5fc4dc58bad83c55fc358d183b459df3` |
| [`concepts/bitcoin-proof-of-work.descriptor`](concepts/bitcoin-proof-of-work.descriptor) | bitcoin-proof-of-work, sha256d-pow | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:4a272bf7249928c03c64044ff558927c0883817730c198bbf5a5b580fa8d512a` |
| [`concepts/block-device.descriptor`](concepts/block-device.descriptor) | block-device, disk | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:37e5a093299daad971f75b1c50cee2a7cbffd24feaa636fccfeca16b71b2019b` |
| [`concepts/core.descriptor`](concepts/core.descriptor) | core, virtual cpu | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:0d82a07023132ed94690061eb57f604fe09eafd16ef066cf7e55c2cff28716b6` |
| [`concepts/ergo-proof-of-work.descriptor`](concepts/ergo-proof-of-work.descriptor) | ergo-proof-of-work, autolykos2 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:89e12d91f96dba46fd065e8314fd6e2e7401271cb6729c43c59a636b626fdd59` |
| [`concepts/linux-kernel-image-arm64.descriptor`](concepts/linux-kernel-image-arm64.descriptor) | linux-kernel-image-arm64, image | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:ba81ff0e6ac58a238906eea2bf0dc6afc73357c8527042a45e144a8d933580b8` |
| [`concepts/linux-kernel-image-x86-64.descriptor`](concepts/linux-kernel-image-x86-64.descriptor) | linux-kernel-image-x86-64, bzimage | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:f13cfdd37d2cecf1f16724ddfb8932407e7392fec545c35c8807b9eeb0d8b7ed` |
| [`concepts/linux-syscalls-aarch64.descriptor`](concepts/linux-syscalls-aarch64.descriptor) | linux-syscalls-aarch64 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:e2cbecaa72dbc341d60653949e8afbc7f3f88d8950ff3647504a2a84ead09900` |
| [`concepts/linux-syscalls-x86-64.descriptor`](concepts/linux-syscalls-x86-64.descriptor) | linux-syscalls-x86-64 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:b0831d35465530bd8f5a0f843b274bf64d600755e75a6de0a7143fd718e1f1ce` |
| [`concepts/pci-function-id.descriptor`](concepts/pci-function-id.descriptor) | pci-function-id, pci-id | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:afcf4c809561d68958f842cde628ea3edb10e805e64100479c87ca05ce246d04` |
| [`concepts/ram.descriptor`](concepts/ram.descriptor) | ram, memory | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:5e808b0aed2ed75986dfed4dc67c3068da98a4e3fb6023d7254403de556cb750` |
| [`concepts/usb-device-id.descriptor`](concepts/usb-device-id.descriptor) | usb-device-id, usb-id | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:c36fa540cc7ad2df4ea7c14f7431e6684290e09b2a9310c66d34283a3d657374` |
| [`concepts/utc.descriptor`](concepts/utc.descriptor) | utc, coordinated universal time | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:932dc0dc74576ab7333a11f753b623e8acb25e1255adad3a7280bd08cc936e6d` |
| [`concepts/utf-8.descriptor`](concepts/utf-8.descriptor) | utf-8 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:807fe79183d1af20b298dede309b80cb76c0da07fa90694889519c01bbfa98b8` |
| [`concepts/virtual-machine.descriptor`](concepts/virtual-machine.descriptor) | virtual-machine, guest | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:d7fc98e94f3c41b6004f4c488c5fb3e1e15068b103c2c2e44ff6ecbf63e984a2` |
| [`concepts/x86-64-v1.descriptor`](concepts/x86-64-v1.descriptor) | x86-64-v1 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:27a3f1997dfb677fa80510cb3509a122ea817f1a7924f089b63227d6aa964ea4` |
| [`contracts/payment/bitcoin-p2wpkh.descriptor`](contracts/payment/bitcoin-p2wpkh.descriptor) | bitcoin-p2wpkh | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:63ef22e280fff29df6fabd1bf757eb2a7a2801de571de86c71a70e3e41e07675` |
| [`contracts/payment/ergo-p2pk.descriptor`](contracts/payment/ergo-p2pk.descriptor) | ergo-p2pk | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:0c29144f372c8fba136ad11ebd31f9cd529770ba8071ffab69cd9aa03a4ed6de` |
| [`contracts/reputation/ergo-reputation-proof.descriptor`](contracts/reputation/ergo-reputation-proof.descriptor) | ergo-reputation-proof, reputation proof | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:98e5193759a666294529bf042da68bab28c39e8dc05d79cf24dbfbd06cc44cd0` |
| [`dependency_sources/service-file.descriptor`](dependency_sources/service-file.descriptor) | service-file, on_filesystem | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:26d90630a398b54b45655ae592fc60423e6d7b464b4f5a8c2a5d31528feb91c6` |
| [`documents/arm-ddi0487a-k.descriptor`](documents/arm-ddi0487a-k.descriptor) | arm-ddi0487a-k | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:3b183e4ef53bb79ef561c6b3f33015607290efa83d9c64535e88f4079620f61a` |
| [`documents/arm-den0022c.descriptor`](documents/arm-den0022c.descriptor) | arm-den0022c | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:046f29679e0fc87512d5889fad38e51a9c67979c18eae109c34b1f78d5efea45` |
| [`documents/bitcoin-core-28.1-arith_uint256.cpp.descriptor`](documents/bitcoin-core-28.1-arith_uint256.cpp.descriptor) | bitcoin-core-28.1-arith_uint256.cpp | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:c1c89451580cccccf3fd7afda054d6bacf56d05083d94f6b848bb5945aa983fb` |
| [`documents/bitcoin-core-28.1-chain.cpp.descriptor`](documents/bitcoin-core-28.1-chain.cpp.descriptor) | bitcoin-core-28.1-chain.cpp | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:8accd05823722096788ac8067c22a2ae81135b130bab08ce10d259e6d8301b5d` |
| [`documents/bitcoin-core-28.1-chainparams.cpp.descriptor`](documents/bitcoin-core-28.1-chainparams.cpp.descriptor) | bitcoin-core-28.1-chainparams.cpp | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:96e10813072035d3ed6b0ad933f27001658af26ceb05f94d0bc13e6859538ff8` |
| [`documents/bitcoin-core-28.1-consensus-params.h.descriptor`](documents/bitcoin-core-28.1-consensus-params.h.descriptor) | bitcoin-core-28.1-consensus-params.h | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:100670d657dfb765faadd8c1320e9d84389f7b00a7cc484b89fffa15648197c2` |
| [`documents/bitcoin-core-28.1-hash.h.descriptor`](documents/bitcoin-core-28.1-hash.h.descriptor) | bitcoin-core-28.1-hash.h | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:eade027a0e79b5f454378fc6858d69e69d40edc6d1de18312240517277eb0b99` |
| [`documents/bitcoin-core-28.1-pow.cpp.descriptor`](documents/bitcoin-core-28.1-pow.cpp.descriptor) | bitcoin-core-28.1-pow.cpp | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:44ae2d36601fd75233b2331752b848dcf898e7e67d471a5502e4c6642c70489f` |
| [`documents/bitcoin-core-28.1-primitives-block.cpp.descriptor`](documents/bitcoin-core-28.1-primitives-block.cpp.descriptor) | bitcoin-core-28.1-primitives-block.cpp | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:85028990401730239c4bae8cbbe68daa4f03646b574107512498ac807d7a4b19` |
| [`documents/bitcoin-core-28.1-primitives-block.h.descriptor`](documents/bitcoin-core-28.1-primitives-block.h.descriptor) | bitcoin-core-28.1-primitives-block.h | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:d850f19ffd89a72f400ed7c80e671ad21f1b9bef844107bf8c9c58af2283ef27` |
| [`documents/bitcoin-core-28.1-primitives-transaction.h.descriptor`](documents/bitcoin-core-28.1-primitives-transaction.h.descriptor) | bitcoin-core-28.1-primitives-transaction.h | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:ba46116d8e3a059d33e4c238ad05e0819dbce1ddb9250bf9eab83dfb04091a2c` |
| [`documents/bitcoin-core-28.1-signet.cpp.descriptor`](documents/bitcoin-core-28.1-signet.cpp.descriptor) | bitcoin-core-28.1-signet.cpp | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:314dd8fdc9d29f3f9da3645f2bed619dc525aff58386439acebd7caa226e1cea` |
| [`documents/bitcoin-core-28.1-uint256.cpp.descriptor`](documents/bitcoin-core-28.1-uint256.cpp.descriptor) | bitcoin-core-28.1-uint256.cpp | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:2288dceb5d914454e151adca6755c6f021d80b5af31a4a869179daa85c10e638` |
| [`documents/busybox-1.37.0-linux-amd64.descriptor`](documents/busybox-1.37.0-linux-amd64.descriptor) | busybox-1.37.0-linux-amd64 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:6032edd36ec6bd6b94b3386ba61c1543ca76ccda9ac90f9dea165075ba72d7f1` |
| [`documents/busybox-1.37.0-linux-arm64.descriptor`](documents/busybox-1.37.0-linux-arm64.descriptor) | busybox-1.37.0-linux-arm64 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:b6ce19ff4a7d3dbfc3be4750a130a22baa904fb1a664d5b03ac8c64a6155a928` |
| [`documents/busybox-1.37.0-source.descriptor`](documents/busybox-1.37.0-source.descriptor) | busybox-1.37.0-source | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:09925112b067f4fdc1cfe43001e0603a698a311578fd0280f0b2cf26ddd4384c` |
| [`documents/bzip2-1.0.8-manual.descriptor`](documents/bzip2-1.0.8-manual.descriptor) | bzip2-1.0.8-manual | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:acd6c7f80f7540d5de767877a69d3ec1f4197433f860376c87aff87e26e84bbc` |
| [`documents/commonmark-0.31.2.descriptor`](documents/commonmark-0.31.2.descriptor) | commonmark-0.31.2 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:bc1a1feeba5d38b27ee022897939d1134a9b81f0b3de0f976eac83e1ba9a90fc` |
| [`documents/devicetree-specification-v0.4.descriptor`](documents/devicetree-specification-v0.4.descriptor) | devicetree-specification-v0.4 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:5d2b2a29b53981114707e6817927228e5d1897b7e1c2e807003f145d2a4406d5` |
| [`documents/dt-schema-v2026.09-chosen.descriptor`](documents/dt-schema-v2026.09-chosen.descriptor) | dt-schema-v2026.09-chosen | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:980a79039fa1287a2c0a9d79f6def84902503e595d991f4f5a1f5ef710436fbf` |
| [`documents/dt-schema-v2026.09-types.descriptor`](documents/dt-schema-v2026.09-types.descriptor) | dt-schema-v2026.09-types | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:b0b419023cc58ea95cb19515d3828330d6961ba53f791de3af8fc05ffb7b3dc9` |
| [`documents/ergo-6.0.8-application-conf.descriptor`](documents/ergo-6.0.8-application-conf.descriptor) | ergo-6.0.8-application-conf | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:d3684f0b3907721b611a25a7b502ad96c2fb9e098917bdfb6332aeef883e9477` |
| [`documents/ergo-6.0.8-autolykos-pow-scheme.descriptor`](documents/ergo-6.0.8-autolykos-pow-scheme.descriptor) | ergo-6.0.8-autolykos-pow-scheme | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:85252bcce965939929d95bb8e4edebf384e86db050c3ee29ce83129126907421` |
| [`documents/ergo-6.0.8-autolykos-solution.descriptor`](documents/ergo-6.0.8-autolykos-solution.descriptor) | ergo-6.0.8-autolykos-solution | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:e0fe6812c2bd57341140285023307959189d212d073b410711abf0c9a2551f98` |
| [`documents/ergo-6.0.8-constants.descriptor`](documents/ergo-6.0.8-constants.descriptor) | ergo-6.0.8-constants | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:af3d8ce8265054932f4b380131bade117357d0d293fc412f28f33d2af458b5a7` |
| [`documents/ergo-6.0.8-difficulty-adjustment.descriptor`](documents/ergo-6.0.8-difficulty-adjustment.descriptor) | ergo-6.0.8-difficulty-adjustment | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:0529c42d219945b7f00e0a7d087cc2d776d6dad5683a4cedf4c6a5c21554709d` |
| [`documents/ergo-6.0.8-difficulty-serializer.descriptor`](documents/ergo-6.0.8-difficulty-serializer.descriptor) | ergo-6.0.8-difficulty-serializer | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:c93ac5bebad82cfd16d5ced64ec34cffcd4ccc9f39370c74a128638fa4379791` |
| [`documents/ergo-6.0.8-header-serializer.descriptor`](documents/ergo-6.0.8-header-serializer.descriptor) | ergo-6.0.8-header-serializer | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:e9d59cf866f4bda7aef73b606f0586e1aceed02cdcd258b5ccbaad2dd873fd7e` |
| [`documents/ergo-6.0.8-header.descriptor`](documents/ergo-6.0.8-header.descriptor) | ergo-6.0.8-header | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:6cc260bedf53136a50534c1f2490da0351642357b053507f202b6abcfd1f77d6` |
| [`documents/ergo-6.0.8-headers-processor.descriptor`](documents/ergo-6.0.8-headers-processor.descriptor) | ergo-6.0.8-headers-processor | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:3ed0a0569c97718984cbba358b474709819d5be9623d6b91b046fbe5c9e77708` |
| [`documents/ergo-6.0.8-mainnet-conf.descriptor`](documents/ergo-6.0.8-mainnet-conf.descriptor) | ergo-6.0.8-mainnet-conf | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:8ce43d3f0a208199efffaf41d3289c66b21ae100d54322fec8f6984feeea751b` |
| [`documents/ergo-6.0.8-openapi.descriptor`](documents/ergo-6.0.8-openapi.descriptor) | ergo-6.0.8-openapi | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:879441f422fa87e64f4cc47bc9eca7cfd87b4a5c7edee2d1fb27aeb3877a3052` |
| [`documents/ergo-eip-37.descriptor`](documents/ergo-eip-37.descriptor) | ergo-eip-37 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:29b3eb3b78b8e040ce1f7b98df6af39e16f7720868661f928c98063bed9fe737` |
| [`documents/ergo-eip-4.descriptor`](documents/ergo-eip-4.descriptor) | ergo-eip-4 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:12a41c7e6bb938cf17be84d19f11f43563613b44b1e430fcf7be2fca3aacf157` |
| [`documents/grpc-protocol-http2.descriptor`](documents/grpc-protocol-http2.descriptor) | grpc-protocol-http2 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:9e433ef2ebc332d91267eaf26df8274132a1e22dfde3061759a65735d8b199a6` |
| [`documents/grpc-status-codes.descriptor`](documents/grpc-status-codes.descriptor) | grpc-status-codes | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:6abcc42cebba4af8ab343a88314c1ebebeded08168e31898bbd92b36f684960d` |
| [`documents/html-4.01.descriptor`](documents/html-4.01.descriptor) | html-4.01 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:6ee7aa2513453a730c58b4c071e9cfa3d68247d3a03ad9625f95a2dfa3ecd69c` |
| [`documents/html-5.2.descriptor`](documents/html-5.2.descriptor) | html-5.2 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:1f5ba9ef00b731e9e856584756b21d59c9a388d0bb580bfbd3da7849bad7494e` |
| [`documents/intel-sdm-325462-093.descriptor`](documents/intel-sdm-325462-093.descriptor) | intel-sdm-325462-093 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:ce69996b326c248efe0ef2482d0d7ed1929b560ebe7645a5ef938122eacfb18a` |
| [`documents/iso-c99-n1256.descriptor`](documents/iso-c99-n1256.descriptor) | iso-c99-n1256 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:3ea5bfb7a85f5d415e7ed0b5752ebe14454e91e35fd85e55389cb0603dc59f0a` |
| [`documents/itu-r-tf-460-6.descriptor`](documents/itu-r-tf-460-6.descriptor) | itu-r-tf-460-6 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:5bc03a0c72a66761b2d19d8f6303249e074dd6927bccd0f332d5c1cd0ee81542` |
| [`documents/linux-6.12-arm64-booting.descriptor`](documents/linux-6.12-arm64-booting.descriptor) | linux-6.12-arm64-booting | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:5e57d69f7dd312d5d7d035cf0c624f061a45c705e51fa60e088ea547cbe8c5af` |
| [`documents/linux-6.12-arm64-elf-hwcaps.descriptor`](documents/linux-6.12-arm64-elf-hwcaps.descriptor) | linux-6.12-arm64-elf-hwcaps | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:a426d476665ac23922c46fd01381a40ae3e273ec1883d5c01d62a3c3a8924fb2` |
| [`documents/linux-6.12-arm64-syscall-abis.descriptor`](documents/linux-6.12-arm64-syscall-abis.descriptor) | linux-6.12-arm64-syscall-abis | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:95cafeabec21378e47564cefc61328cc4e372fb198d11280d16628dfd282ea37` |
| [`documents/linux-6.12-devices.descriptor`](documents/linux-6.12-devices.descriptor) | linux-6.12-devices | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:1f01f0bb2bf2cc12107a8b08a0f5c801fe0089da9c85e92875e09bfa74e51149` |
| [`documents/linux-6.12-initramfs-buffer-format.descriptor`](documents/linux-6.12-initramfs-buffer-format.descriptor) | linux-6.12-initramfs-buffer-format | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:5b9980a407925894f7a0ba2e8ecef641aab664d596443b25ae38577c82aa816f` |
| [`documents/linux-6.12-pci-ecam.descriptor`](documents/linux-6.12-pci-ecam.descriptor) | linux-6.12-pci-ecam | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:f3163b6f9b82be5f08478d38efa1d212d5dc92cfcac18a7cacc65c7c3f011e65` |
| [`documents/linux-6.12-pci-regs.descriptor`](documents/linux-6.12-pci-regs.descriptor) | linux-6.12-pci-regs | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:5df25b41994fd7004752440a73bbb186dcb9f1c7e9f0c141f76e6de3a5f06676` |
| [`documents/linux-6.12-psci-binding.descriptor`](documents/linux-6.12-psci-binding.descriptor) | linux-6.12-psci-binding | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:acc2bc84babcbbc471aca18e67e6547a25eb1f13c20074cb5283fcf585fd1f5f` |
| [`documents/linux-6.12-syscall-64-table.descriptor`](documents/linux-6.12-syscall-64-table.descriptor) | linux-6.12-syscall-64-table | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:775eada7a29776c93b7c7872d4bbe3dfd24616d78489b8cae621b9db33c38e03` |
| [`documents/linux-6.12-syscall-table.descriptor`](documents/linux-6.12-syscall-table.descriptor) | linux-6.12-syscall-table | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:6d5ada2121f7656e1d6c40f77d7a9b2a7bbe8363bd5e3e294f4a770a82b4b996` |
| [`documents/linux-6.12-x86-boot-protocol.descriptor`](documents/linux-6.12-x86-boot-protocol.descriptor) | linux-6.12-x86-boot-protocol | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:2f142b326e8783f5aa9f5a8697a4c186a392ec388cadd2ebafc5c4e80d0dee08` |
| [`documents/linux-6.12-x86-zero-page.descriptor`](documents/linux-6.12-x86-zero-page.descriptor) | linux-6.12-x86-zero-page | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:8876c1e1b8ef91d327933577ac7b64a88bc2af816057a5a18d9e7d48b8392278` |
| [`documents/man-pages-6.10.descriptor`](documents/man-pages-6.10.descriptor) | man-pages-6.10 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:babd49adcf7c071a3748bec45672d09b14eea613a63f1f712c3aaa7006ba57d7` |
| [`documents/openapi-3.0.2.descriptor`](documents/openapi-3.0.2.descriptor) | openapi-3.0.2 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:1d505b3eaece412105d28362a79d132d36bc16db7102b92a43bb404605a70895` |
| [`documents/pdf-32000-1-2008.descriptor`](documents/pdf-32000-1-2008.descriptor) | pdf-32000-1-2008 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:a73356deb7a897fd49a57d82083c72e7aafa73fbd303585a101d901c63b7fb73` |
| [`documents/posix-2024-base-definitions-chapter-3.descriptor`](documents/posix-2024-base-definitions-chapter-3.descriptor) | posix-2024-base-definitions-chapter-3 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:6005cf4a90b41d048fa525f86f8b411ce9689af3662318eda632489ebbe71f43` |
| [`documents/posix-2024-pax.descriptor`](documents/posix-2024-pax.descriptor) | posix-2024-pax | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:27af74afeba5e7395ab5225620b833ac15fa0afce143da066f5122311ee83db1` |
| [`documents/protobuf-dev-encoding-7712b0c3.descriptor`](documents/protobuf-dev-encoding-7712b0c3.descriptor) | protobuf-dev-encoding-7712b0c3 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:40e8cc724e569d773609fdcf3bb5b44d86aaef4ded471dac93d147d30c97e85a` |
| [`documents/protobuf-dev-proto3-spec-7712b0c3.descriptor`](documents/protobuf-dev-proto3-spec-7712b0c3.descriptor) | protobuf-dev-proto3-spec-7712b0c3 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:725034291ddf73b1a2d6310aa27d3b9127e2a9b03815121ac43ac84d8ed7ea83` |
| [`documents/restructuredtext-0.21.2.descriptor`](documents/restructuredtext-0.21.2.descriptor) | restructuredtext-0.21.2 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:b38613e9bc60afcacca329f48422df84ddc86b0e4d1d115cf4f48c92a4cc6c36` |
| [`documents/rfc-1034.descriptor`](documents/rfc-1034.descriptor) | rfc-1034 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:b4b173835c18fd656427a50076fb03c5eca15dade434f2fc9c25f4fb6cf8ad5f` |
| [`documents/rfc-1035.descriptor`](documents/rfc-1035.descriptor) | rfc-1035 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:2d7c6e59ab5cf9e7e762daf38999a41a6a59b871dab31edcd8b0c22a5f15fdcb` |
| [`documents/rfc-20.descriptor`](documents/rfc-20.descriptor) | rfc-20 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:84f7dcc354b3bba9733ebef67f6eb6b2244fb77f7d6663da55e2fbb5f0614d29` |
| [`documents/rfc-2045.descriptor`](documents/rfc-2045.descriptor) | rfc-2045 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:54ffa4e506ad252d7f384bd48eb156d6de5f14c1bdd8a1c78fe297ad14ecd831` |
| [`documents/rfc-3629.descriptor`](documents/rfc-3629.descriptor) | rfc-3629 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:4ca9044f3185d03e6f6b88963be6b5e17779559cc6581b2ee3e6b5a7fd1c3153` |
| [`documents/rfc-3986.descriptor`](documents/rfc-3986.descriptor) | rfc-3986 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:b82b54a53576b8b448a8bfe8bc12b8b2056ca826288d602c8c387819c109090c` |
| [`documents/rfc-5234.descriptor`](documents/rfc-5234.descriptor) | rfc-5234 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:d9d6cce639e2cef430f0813f99c2e81d3c44c8af174e18754413eeaa17a472c7` |
| [`documents/rfc-5322.descriptor`](documents/rfc-5322.descriptor) | rfc-5322 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:1d5e52bfd0c5f16d7ed95f381df0dd354d0fc396eedc7d5387f369ce415795ae` |
| [`documents/rfc-7405.descriptor`](documents/rfc-7405.descriptor) | rfc-7405 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:f986bf6aaa04c0af7edea09da27414f7cdb53c002ebb277dd833e273cc7cb109` |
| [`documents/rfc-768.descriptor`](documents/rfc-768.descriptor) | rfc-768 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:77a59bae739ceefb817ed08f75bdff3cdff2bf7d6ab799c4404844aea05a2a27` |
| [`documents/rfc-791.descriptor`](documents/rfc-791.descriptor) | rfc-791 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:9863e6625afcd13043aadf6a25a4f2f402e818bf2678dedb98fb84b12633df48` |
| [`documents/rfc-8259.descriptor`](documents/rfc-8259.descriptor) | rfc-8259 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:5f47299cb9e5b67f19f5a7944b80fa2e079b68cf83ccf27e0bc8ceebfa8e6745` |
| [`documents/rfc-8785.descriptor`](documents/rfc-8785.descriptor) | rfc-8785 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:c2d16299d8731e5f3f632265b91b9a6dc196cda7b4867bcc90e6fd6e5d888e1c` |
| [`documents/rfc-9110.descriptor`](documents/rfc-9110.descriptor) | rfc-9110 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:206a040c1f5f0a56a0b98b0c9dd88e4e4ae80dbbf2038f7fb1b7142d660e97bc` |
| [`documents/rfc-9112.descriptor`](documents/rfc-9112.descriptor) | rfc-9112 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:9c99fc93cbfdd6ac6fa34c6c845183fe95f90e1f36f71ebf55b31c90693c1d9b` |
| [`documents/rfc-9113.descriptor`](documents/rfc-9113.descriptor) | rfc-9113 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:d0b745d7305b36d00455d087b372158d5a27078e67ec8074d8015566594e1eaa` |
| [`documents/rfc-9293.descriptor`](documents/rfc-9293.descriptor) | rfc-9293 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:398fa45cb32fb2a940b2ab0c810177e3717c5012227896a050ba45152892bd79` |
| [`documents/sec1-v2.descriptor`](documents/sec1-v2.descriptor) | sec1-v2 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:d0f6afa3dfcc2748ef129978d65384015a5d46766737b3ba4498fb55e42f03fe` |
| [`documents/sigma-6.0.7-colls.descriptor`](documents/sigma-6.0.7-colls.descriptor) | sigma-6.0.7-colls | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:e1bfbf374a886bdcfb582fb99f340db98eb8145eab5f4bb828533fe339ec64b2` |
| [`documents/sigma-6.0.7-ergobox.descriptor`](documents/sigma-6.0.7-ergobox.descriptor) | sigma-6.0.7-ergobox | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:4c9355a4248881473adcd65ab1cf3a9cf20759416e49f1c86b9615436aa35dd9` |
| [`documents/sigma-6.0.7-ergotree.descriptor`](documents/sigma-6.0.7-ergotree.descriptor) | sigma-6.0.7-ergotree | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:157818e2a7a459d167615d516c3fc9abce3c4b04e365fc98b17c327aa0e7052b` |
| [`documents/stone.descriptor`](documents/stone.descriptor) | stone | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:e87dfc518596a949795946ee8af1733921131a55d8f9e18361639e92187e74dd` |
| [`documents/tis-elf-1.2.descriptor`](documents/tis-elf-1.2.descriptor) | tis-elf-1.2 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:9051731284d759b9053407f7e9d0dc83978572544a01e93fdd7896373f9e0f14` |
| [`documents/unicode-18.0.0-unicodedata.descriptor`](documents/unicode-18.0.0-unicodedata.descriptor) | unicode-18.0.0-unicodedata | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:23f668dd86e5291d69da30b88efe5d661ee6b046776d092522f32f5aa6c6dc36` |
| [`documents/usb-2.0-specification.descriptor`](documents/usb-2.0-specification.descriptor) | usb-2.0-specification | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:af8df0f995e437cd1d33f8fc5be61bc9100f5ccb7edb068bbcf51c0105634347` |
| [`documents/virtio-1.3.descriptor`](documents/virtio-1.3.descriptor) | virtio-1.3 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:3ab2647e5e7f539ab389a146a61c57eaeaf8db564d294f474f94df61a0989b78` |
| [`documents/wg21-n4861.descriptor`](documents/wg21-n4861.descriptor) | wg21-n4861 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:8eeaca7832d0416848125839f64a483c1648be1359ed7b51302dc72f82d1d4ee` |
| [`documents/yaml-1.2.2.descriptor`](documents/yaml-1.2.2.descriptor) | yaml-1.2.2 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:3f3d0f3346f458aced4d809ca9c46999de605c79bc6293b97f2e190c4622b928` |
| [`environment_formats/any.descriptor`](environment_formats/any.descriptor) | any, text | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:67ddb2bc6c72c7b598676739f2765ca4b503227dcf0480d81658a362845f209d` |
| [`facts/architecture_resources/device-id.descriptor`](facts/architecture_resources/device-id.descriptor) | device-id | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:863a754d3835cc43be162037c12c287bf15f3a807640b52e563983e3edfa10e0` |
| [`facts/architecture_resources/device-links.descriptor`](facts/architecture_resources/device-links.descriptor) | device-links, nvlink | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:55b539c38282cabed20c13410bc1acea0a7deb0661f75d47b08f8af3fcb363b5` |
| [`facts/architecture_resources/device-place.descriptor`](facts/architecture_resources/device-place.descriptor) | device-place, location | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:c0b7eaffb41630b8aa58bdffe6d059b5f6c0cf31e03ff24b469919b43867f0c0` |
| [`facts/architecture_resources/pci-model.descriptor`](facts/architecture_resources/pci-model.descriptor) | pci-model, pci | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:5bc9d7fc6b1c80e3dec4caf4cba7d0042426cd046c07cdfd24d79097748ec5b1` |
| [`facts/architecture_resources/usb-model.descriptor`](facts/architecture_resources/usb-model.descriptor) | usb-model, usb | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:c92723d064f910b1a66df6c4182be3dad35491fe1ee00150559840f563bedd91` |
| [`facts/start_receipt/device-models.descriptor`](facts/start_receipt/device-models.descriptor) | device-models | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:e3aecddbd94c0a35f9de1a48a70a6158d8a85670b1ea5836b9bd9c3b77390c21` |
| [`facts/start_receipt/guest-kernel.descriptor`](facts/start_receipt/guest-kernel.descriptor) | guest-kernel, kernel | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:6b1fe5fe1d8f2767400f3a2905ec7d3f34566aa05faea96c065e99d93e48a236` |
| [`facts/uri/address-expiry.descriptor`](facts/uri/address-expiry.descriptor) | address-expiry, expiry | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:8269ea6958db859fb74f2ee80936e100b68fa47dcb1ff5849aea33177513b19e` |
| [`fault_reasons/instance-hibernated-unannounced.descriptor`](fault_reasons/instance-hibernated-unannounced.descriptor) | instance-hibernated-unannounced, instance_hibernated_unannounced | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:86ebb5ced56b78f1de021b1a7b699f3000db331c3335d5c0b04b53898a3be3c9` |
| [`fault_reasons/instance-stopped-unannounced.descriptor`](fault_reasons/instance-stopped-unannounced.descriptor) | instance-stopped-unannounced, instance_stopped_unannounced | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:b0e17293e0dde8b8ba048e26a1ad06b753165c5b337d9d97742a9a07f3b18d9a` |
| [`fault_reasons/killed-with-mu.descriptor`](fault_reasons/killed-with-mu.descriptor) | killed-with-mu, killed_with_mu | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:f24efd10cc1a397921dd9c39055a20d62509295dc1bfb9fa8604fffecd964e70` |
| [`fault_reasons/maintenance-overcharged.descriptor`](fault_reasons/maintenance-overcharged.descriptor) | maintenance-overcharged, maintenance_overcharged | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:a7f61668079fa4108c3e2930e1ac78869f63ac62df9f35b8f4f63ac22f6b7322` |
| [`fault_reasons/maintenance-while-unreachable.descriptor`](fault_reasons/maintenance-while-unreachable.descriptor) | maintenance-while-unreachable, maintenance_while_unreachable | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:4c183bdf1f94f70aa26365d4c6b056723bcc51437815725af3b2dacd58f8e118` |
| [`fault_reasons/statement-contradicts-receipt.descriptor`](fault_reasons/statement-contradicts-receipt.descriptor) | statement-contradicts-receipt, statement_contradicts_receipt | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:e6b24eae9b77d4b39c6ba0ee50216ba577766f6984c2db40dc6e5beeb651319c` |
| [`fault_reasons/statement-inconsistent.descriptor`](fault_reasons/statement-inconsistent.descriptor) | statement-inconsistent, statement_inconsistent | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:e9003413e33f8d33fd41daff5606d2736c724c2787e016277598c7b29e5dd0e4` |
| [`fault_reasons/statement-overcharged.descriptor`](fault_reasons/statement-overcharged.descriptor) | statement-overcharged, statement_overcharged | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:321b6fa564b722927f3e46240559a7f0a5a705ae0eec22244af9e21588a535c0` |
| [`ledgers/bitcoin-mainnet.descriptor`](ledgers/bitcoin-mainnet.descriptor) | bitcoin-mainnet | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:a4c4afc81e47419be4643a0031f19b2d68f517e6f026012dfc20c5048c43ab58` |
| [`ledgers/bitcoin-regtest.descriptor`](ledgers/bitcoin-regtest.descriptor) | bitcoin-regtest | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:a86999e076aad0eae70658a749c3d911d4bcb83c948ac94babb15537addca254` |
| [`ledgers/bitcoin-signet.descriptor`](ledgers/bitcoin-signet.descriptor) | bitcoin-signet | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:0fda18675a44289252e29b7dc823e5321b41d31a5186c14c48010e05ada367b2` |
| [`ledgers/bitcoin-testnet.descriptor`](ledgers/bitcoin-testnet.descriptor) | bitcoin-testnet | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:49fc92ff8f740d41467280f26c46db00f229d48b4add5754f1ddbd04c8485624` |
| [`ledgers/ergo-mainnet.descriptor`](ledgers/ergo-mainnet.descriptor) | ergo-mainnet | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:47d2aa66fbc6717486695f07a61a1e6d34cb10bae0465c9d77703cbc6849ba59` |
| [`lexicons/technical-english-core.descriptor`](lexicons/technical-english-core.descriptor) | lexicon | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:07d4d1f97714c3ea8fb7afb85b8bdae36907066bd5d53ae5e806999569db1171` |
| [`limits/calls.descriptor`](limits/calls.descriptor) | calls, rate limit | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:b163721ea6021460acca874708dec1d808e4b7a8a85d75da44dd12a87de480ce` |
| [`limits/chat-message-bytes.descriptor`](limits/chat-message-bytes.descriptor) | chat-message-bytes | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:88fc457933f8343be9e672c130b908a97a9fbfbdc507df599ca3becdbc7ed6d0` |
| [`limits/chat-stored.descriptor`](limits/chat-stored.descriptor) | chat-stored | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:ba356522712050b8713f755ebd9cb76b0a2b0e01e96860b3a0a90c249e0a014c` |
| [`limits/descendant-accounts.descriptor`](limits/descendant-accounts.descriptor) | descendant-accounts | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:4709fc39ad44959d4055e26863ba86d996b04491de5d07bcdb20cf1cc964e434` |
| [`limits/descendant-depth.descriptor`](limits/descendant-depth.descriptor) | descendant-depth | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:83965fb85587850aca49aeabeae00d66517a0e9a580f61509e282efb77949d26` |
| [`limits/hibernated-disk.descriptor`](limits/hibernated-disk.descriptor) | hibernated-disk | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:6c45a8cc720cd9987735442c0e328add33936a12b78e1488dea0608b9badc256` |
| [`limits/hibernated-instances.descriptor`](limits/hibernated-instances.descriptor) | hibernated-instances | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:323bb5a5d9a7996bcfc6cb7fbfa8e22a38e20d61f70c5abd25fa5688f6da5d78` |
| [`limits/network-bytes-per-day.descriptor`](limits/network-bytes-per-day.descriptor) | network-bytes-per-day | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:cdfaef07f7cfd0961c1fbf43ea7a133f8dcf2ed36f4c06dbdbabca12132b9d2a` |
| [`limits/network-rate.descriptor`](limits/network-rate.descriptor) | network-rate | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:45ece256637e2f4b91bad6d4735c6703f22eee78c4e98851ff7f2b3b601bf9d6` |
| [`limits/recursion-hops.descriptor`](limits/recursion-hops.descriptor) | recursion-hops | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:3d279398fd943e731a906c412fc6c6d33cf37a1156f6ad2c4c19517fc3a5f732` |
| [`networks/all-addresses.descriptor`](networks/all-addresses.descriptor) | all-addresses, *, internet | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:b6f06b5e9098d24b44dea93f1f2153271f00684ea8f2649715a5de1a77cefa9c` |
| [`networks/celaut-instances.descriptor`](networks/celaut-instances.descriptor) | celaut-instances | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:50c598d9775ab8dd7f2fe138c6c5e3015318dcf61bc3892598b14ae8839afbc2` |
| [`networks/host-name.descriptor`](networks/host-name.descriptor) | host-name, domain, dns | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:12ba9509c5afaf431f38c248dbd11d46a992824c0ecd895ab4c35dee686d028d` |
| [`networks/proof-of-work.descriptor`](networks/proof-of-work.descriptor) | proof-of-work, pow | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:24de69b2ce51d4a5642bc03dd033fcae00705cdd50b3dc6fa3f4596354cac1ad` |
| [`opinion_types/celaut-node-fault.descriptor`](opinion_types/celaut-node-fault.descriptor) | celaut-node-fault, fault report | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:b1b31ea5a6bb30c2cfb7ba27e2224f9faf8a420d2ab3c000d349b9fbdfa72673` |
| [`opinion_types/celaut-node-locator.descriptor`](opinion_types/celaut-node-locator.descriptor) | celaut-node-locator, locator, peer source | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:c06f66b5290c291ed4aa801727248fc1870155752fe89c5202cc0c05385ed978` |
| [`opinion_types/celaut-node.descriptor`](opinion_types/celaut-node.descriptor) | celaut-node, node | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:a55d86c526b8f5ce4bdad9a286174755d664e1a6208c340c714586722c026fc6` |
| [`opinion_types/descriptor-subset.descriptor`](opinion_types/descriptor-subset.descriptor) | descriptor-subset, subset | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:e069ff0123cbae75b91c1bdbdcee9a247cc9c90eece01bec5f95b1b5b9490061` |
| [`opinion_types/descriptor-synonym.descriptor`](opinion_types/descriptor-synonym.descriptor) | descriptor-synonym, synonym | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:652c692f0280e64974fe2480bb7258131ee96eccba2a60ac6e86e7da13e34570` |
| [`opinion_types/plain-text.descriptor`](opinion_types/plain-text.descriptor) | plain-text, text | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:d4e625ade1164a5e121ec1d8a006a26c5ec845df3fffdcf9d1a176230901d02d` |
| [`policies/api_slot/access.descriptor`](policies/api_slot/access.descriptor) | access | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:ec5f4ea6d16796c943e5122e5ec0f92fc3a5f78419e4be23a40b212418a25a6c` |
| [`policies/api_slot/tunnel_auth.descriptor`](policies/api_slot/tunnel_auth.descriptor) | tunnel_auth | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:293c4098441f2e87312ef2c66919826ab14ca07f42046fd94e710056d88ddfd6` |
| [`policies/api_slot/wake.descriptor`](policies/api_slot/wake.descriptor) | wake | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:4d4932121b8cb624f1e62129a017634d307f46ab7ce3c8e66b81b120b3ad5ac7` |
| [`policies/balance_statement_request/remaining-hops.descriptor`](policies/balance_statement_request/remaining-hops.descriptor) | remaining-hops, hops | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:e532ccb51bfee84540bae02734bc4e585d5eb0535b020c69ec11cf967660b276` |
| [`policies/configuration/device-selection.descriptor`](policies/configuration/device-selection.descriptor) | device-selection | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:e64cd35632bccb64c53b69ccb8754e842b7d72f8e9a9e9de5b72f5a748951b03` |
| [`policies/configuration/instance-name.descriptor`](policies/configuration/instance-name.descriptor) | instance-name | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:d0d51f89baa4ddefa76908e40a55351fe7896b3d8875d81d61aa43648585dc21` |
| [`policies/container_init/config-file.descriptor`](policies/container_init/config-file.descriptor) | config-file, configuration file, __config__ | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:0f389a6a5ec5d644f180f509f5fd14a9f62582cbe1c087db699e947c3e918257` |
| [`policies/container_init/guest-kernel.descriptor`](policies/container_init/guest-kernel.descriptor) | guest-kernel, kernel | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:db889dde537e304ceea2b9a368882ddbbed33f6309193ffb8e75446242a29a5e` |
| [`policies/container_init/notice.descriptor`](policies/container_init/notice.descriptor) | notice, stop notice, hibernate notice | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:a6f58073afb4f4b9e5f4963c3a6f87242424b0e534cf1e5ffa8096e3158c39d1` |
| [`policies/device/attach.descriptor`](policies/device/attach.descriptor) | attach | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:9b4354358c4ece95375eb7932cd339277edf0d8cc00100b75eb1e45dc8cea572` |
| [`policies/device/bitstream.descriptor`](policies/device/bitstream.descriptor) | bitstream, fpga | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:90f6049b0a0480fd1717caeae2e586abe8e60bbebf35a7e4b091336033471d68` |
| [`policies/device/detach-notice.descriptor`](policies/device/detach-notice.descriptor) | detach-notice | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:2bcd929cdf14c7e2d25504515c7451441625edfa018c5f39d504384474e3fb48` |
| [`policies/device/link.descriptor`](policies/device/link.descriptor) | link | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:caa2c6b33025e9014c863d0f150d161abbfaa63e3e7f0a4234e9f56cf52aab0f` |
| [`policies/filesystem_entry/share.descriptor`](policies/filesystem_entry/share.descriptor) | share | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:fcb62eef8549df2d4bab5ce02f126cb1863d69cb8c12e6892530c23c3637832f` |
| [`policies/filesystem_root/entry_metadata.descriptor`](policies/filesystem_root/entry_metadata.descriptor) | entry_metadata | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:0d6def1044dafbc352873edbe3e0938f52c66dc5ccc03b9f5aae594791f60917` |
| [`policies/filesystem_root/read_mode.descriptor`](policies/filesystem_root/read_mode.descriptor) | read_mode | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:998278b95ccc0600fbb00e289f0a5be02fe3c61d35042b79789a81ad80e718ea` |
| [`policies/network/template.descriptor`](policies/network/template.descriptor) | template | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:14eeb9b9d85e354a7eb3cfbb4e59ae580d71852193067ac51472b5f888aa3b28` |
| [`policies/recursion_guard/remaining-hops.descriptor`](policies/recursion_guard/remaining-hops.descriptor) | remaining-hops, hops | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:e532ccb51bfee84540bae02734bc4e585d5eb0535b020c69ec11cf967660b276` |
| [`policies/tunnel_request/receipts.descriptor`](policies/tunnel_request/receipts.descriptor) | receipts, tunnel receipts, checkpoints | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:d833f705c551b72bb1952fbb901af021222c777333d4ded0f35c48c62f633bf6` |
| [`policies/tunnel_request/remaining-hops.descriptor`](policies/tunnel_request/remaining-hops.descriptor) | remaining-hops, hops | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:e532ccb51bfee84540bae02734bc4e585d5eb0535b020c69ec11cf967660b276` |
| [`prices/node/build.descriptor`](prices/node/build.descriptor) | build, build_mu | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:d4167fcecd64709a058ccc6364a18eafeb79bb8be015872c1298fec1c1f57569` |
| [`prices/node/cpu-time.descriptor`](prices/node/cpu-time.descriptor) | cpu-time, cpu_mu_per_vcpu_hour | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:ddb214e8347fe80c5558fcc04f01df69686f0cee43859de6650d029d62f5e0eb` |
| [`prices/node/device-time.descriptor`](prices/node/device-time.descriptor) | device-time | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:15fda7e2af820ecb302aec5b5e15c7e2135ec89ec87560bf9b786abc9ebcefea` |
| [`prices/node/disk-time.descriptor`](prices/node/disk-time.descriptor) | disk-time, disk_mu_per_gib_hour | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:61bd9f94de2eee1485dcc10ef2b9cf13ea58ea859c47827b98a308719eafc19d` |
| [`prices/node/kept-state.descriptor`](prices/node/kept-state.descriptor) | kept-state, hibernated disk | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:6a57d5723cb1e37c492c5f4b177b1cdbe361eef93f03adabddac7cec802e3653` |
| [`prices/node/memory-time.descriptor`](prices/node/memory-time.descriptor) | memory-time, ram_mu_per_gib_hour | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:01fa1106cf9f8b8b9c3742a5b3652d129eb16de28c9f26045ad2315cb14553d6` |
| [`prices/node/modify-resources.descriptor`](prices/node/modify-resources.descriptor) | modify-resources, modify_resources_mu | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:9a38d89d40ff7913d6da3f444ad81cd68d28340ab8b36024df65e50d54d60054` |
| [`prices/node/network-bytes.descriptor`](prices/node/network-bytes.descriptor) | network-bytes, net_mu_per_gib | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:aa3f53e182827af590d82a9b92a9a59c6e8e5b46b9edc861a7b4d64943b9c007` |
| [`prices/node/statement-query.descriptor`](prices/node/statement-query.descriptor) | statement-query, statement_query_mu | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:0563ca23e02bf9713803fbe7dd545aa9bb651043224b3907179b08221b1786fa` |
| [`prices/node/statement-row.descriptor`](prices/node/statement-row.descriptor) | statement-row, statement_row_mu | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:5971171ca9a513d1a29c371479a96a63b8001a4410ba23616e3f766f1a77fbdc` |
| [`prices/node/tunnel-open.descriptor`](prices/node/tunnel-open.descriptor) | tunnel-open, tunnel_open_mu | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:8e0cc6cf043e721a0e5a6bfad65d2842a638a5cfabf62cda1deab245774c65b6` |
| [`prices/service/call.descriptor`](prices/service/call.descriptor) | call, mu_per_call | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:6a700fdfcd668855f1c59b315f94dfd36cc9f0923d90003b98fdb44317205c5a` |
| [`prices/service/unlimited-hour.descriptor`](prices/service/unlimited-hour.descriptor) | unlimited-hour, mu_per_hour | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:6f7e765cc288ab9ece1e0cad4cf96df9bcc19dd47735b061b8c02b9e283dc8a0` |
| [`proof_of_work/blake2b-trailing-zeros.descriptor`](proof_of_work/blake2b-trailing-zeros.descriptor) | blake2b-trailing-zeros, blake2b | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:ce5d990e71d5a91b696b81eb37be9542d89928134969a9e750647466f6ff58be` |
| [`proof_of_work/leading-zero-bits.descriptor`](proof_of_work/leading-zero-bits.descriptor) | leading-zero-bits | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:951086d1e5e64950856a437d0c5f8fa343093c3c3ba75bf258744a18a37938a9` |
| [`protocols/address/bee-rpc.descriptor`](protocols/address/bee-rpc.descriptor) | bee-rpc | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:f81d640d1b23bf69de862f172e505ff09178f5399bcbf66676d3d8f06e3e91c4` |
| [`protocols/address/celaut-gateway.descriptor`](protocols/address/celaut-gateway.descriptor) | celaut-gateway | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:3042212907fbf88acbaa1b383a0eadb8d486c23d2ef08b1331ca58a5017e5197` |
| [`protocols/address/ergo-p2p.descriptor`](protocols/address/ergo-p2p.descriptor) | ergo-p2p | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:1a4744795b8a12713682d7138811d886055cd82761683ef25ea16b7a6f715c54` |
| [`protocols/address/ergo-rest.descriptor`](protocols/address/ergo-rest.descriptor) | ergo-rest | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:9628405ccd33a3ce1a0292f093e91bae6452610d7dcdbb911c546e7e4661847e` |
| [`protocols/address/grpc.descriptor`](protocols/address/grpc.descriptor) | grpc | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:a025cf79a4046ba54e7fc455c13027e0e9ee57be979bf93b476814741e6a5a08` |
| [`protocols/address/http2.descriptor`](protocols/address/http2.descriptor) | http2 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:5916852c45a409296cac596aac1d08507124af66c8e0a27433a4a50ccdad864b` |
| [`protocols/address/tcp.descriptor`](protocols/address/tcp.descriptor) | tcp | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:f231eda272e04b143308fe2e5259580f0b0f4289f2852ebac19a130a7eecbff1` |
| [`protocols/address/tls.descriptor`](protocols/address/tls.descriptor) | tls | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:1bc8961d57bafb9ff7791e814b39ed8134134bbda4236bb027981e12dff4567a` |
| [`protocols/address/tor-onion-v3.descriptor`](protocols/address/tor-onion-v3.descriptor) | tor-onion-v3 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:9e505bce85c665ab0f1a465ce298985fbfbee055ba313fc2e5992324155b09cc` |
| [`protocols/address/udp.descriptor`](protocols/address/udp.descriptor) | udp | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:5efaeeb32ddb37653a0655b6e3610920fa23e2e9f50a4750103990f1f6c9ef19` |
| [`quantities/benchmarks/float-ops.descriptor`](quantities/benchmarks/float-ops.descriptor) | float-ops, flt_ops_per_sec | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:316eccf965c1162137911e83a5fbecd9b3bbe63be129dc25cd78a0a1fa0af7e7` |
| [`quantities/benchmarks/int-ops.descriptor`](quantities/benchmarks/int-ops.descriptor) | int-ops, int_ops_per_sec | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:562b42377a4302d55f5c6eb67ec43bbff6043abdfbe6e0a65aaaa9d7034ef304` |
| [`quantities/benchmarks/memory-bandwidth-1gib.descriptor`](quantities/benchmarks/memory-bandwidth-1gib.descriptor) | memory-bandwidth-1gib, mem_bandwidth_1gib_bytes_per_sec | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:b0f151f1851ec29faf41f5726163df5d9b9c69e5b57df1688941b6d7a509321d` |
| [`quantities/benchmarks/memory-bandwidth-256mib.descriptor`](quantities/benchmarks/memory-bandwidth-256mib.descriptor) | memory-bandwidth-256mib, mem_bandwidth_256mib_bytes_per_sec | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:fc5f0b93b5113d1c2eaba2ba35fb92133c0f3fb3e65b742c2f3e9ae7954fa1ca` |
| [`quantities/benchmarks/memory-bandwidth-64mib.descriptor`](quantities/benchmarks/memory-bandwidth-64mib.descriptor) | memory-bandwidth-64mib, mem_bandwidth_64mib_bytes_per_sec | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:4b75536b199d4c6ecf4fb1acb6b4b9b5617b4fca404f783ceded674911b5b907` |
| [`quantities/benchmarks/sha256-hashes.descriptor`](quantities/benchmarks/sha256-hashes.descriptor) | sha256-hashes, sha256_hashes_per_sec | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:fe19e6621093c35d809cc11a029d8045151e7a2eaa4e565c9ed6cc484391d6c8` |
| [`quantities/resources/cpu.descriptor`](quantities/resources/cpu.descriptor) | cpu, vcpu, cores | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:77dd736e75bdeb1e80880cc0846f3eb1b877b9ce5ffa5f8c27130a6bd79cff48` |
| [`quantities/resources/device-memory.descriptor`](quantities/resources/device-memory.descriptor) | device-memory, vram | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:9ae543de599cdd14db66d4355bdd646174bb8b01f5e59ab7648b005ebbc1c753` |
| [`quantities/resources/disk.descriptor`](quantities/resources/disk.descriptor) | disk, disk space, root filesystem | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:fd001c21e3baf58e454ef93328c4972f64d5491bd50dccb3f0901761c665ee3c` |
| [`quantities/resources/memory.descriptor`](quantities/resources/memory.descriptor) | memory, ram | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:74ee6aa6043c58e35ee68c959bedb15dd3e780bfac613a02b91180fa425340cb` |
| [`signatures/schemes/ed25519.descriptor`](signatures/schemes/ed25519.descriptor) | ed25519 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:4f6627ba8d9d754fe347b132427ca29a1b02aacd56440936d3ee21a006ff5df6` |
| [`terms/conditions/closed-growth.descriptor`](terms/conditions/closed-growth.descriptor) | closed-growth | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:db6d15cc629bd74e770b7d331a3cc2637adc3ba6639d85b8215b1b67d75218dc` |
| [`terms/conditions/disk-over-at-most.descriptor`](terms/conditions/disk-over-at-most.descriptor) | disk-over-at-most | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:0dd05a09fbf7064f5efe9dd09d38125f0a2465d233ef58c8e1438e3b83d154cf` |
| [`terms/conditions/hibernated-reclaim.descriptor`](terms/conditions/hibernated-reclaim.descriptor) | hibernated-reclaim | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:ee207312e0d7ace5b7a65d7c91149236e2d0db91b4ef7bd0e82f32b66e7d74c6` |
| [`terms/conditions/on-close.descriptor`](terms/conditions/on-close.descriptor) | on-close, on_close | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:bbd848a301b6a86dfed6f0664d40e2a63e9db61c74325a2623e04da6983790f2` |
| [`terms/conditions/scarcity-curve.descriptor`](terms/conditions/scarcity-curve.descriptor) | scarcity-curve, scarcity_curve | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:6be0230f68e3f961fcfcf6140a4e2c352e3a71b62c5de5b79cdbcbcdd3a5617f` |
| [`terms/conditions/schedule.descriptor`](terms/conditions/schedule.descriptor) | schedule, activity window | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:43628b074b65437bfde3853b91f0a0c3f47abf3061bd63a884e717d6e63f4b1a` |
| [`terms/promises/device-wipe.descriptor`](terms/promises/device-wipe.descriptor) | device-wipe | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:a0bf83b2ff63137ebc640c543a73138f78942267b6c87741a023890baa1ecd58` |
| [`terms/promises/free-below-load.descriptor`](terms/promises/free-below-load.descriptor) | free-below-load, free_while_scarcity_below | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:4c96ed34634a6921883fd0a7d96f7a7d34a93e7e24e9c39bc7a1f5fd39c44d17` |
| [`terms/promises/hibernated-grace.descriptor`](terms/promises/hibernated-grace.descriptor) | hibernated-grace, suspended_grace | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:60ea27c3e518b5b293439637a7c05e60b3916681ec982a0c6a178f77258ac381` |
| [`terms/promises/launch-load.descriptor`](terms/promises/launch-load.descriptor) | launch-load, launch_scarcity | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:00b66bfb02891f28105ae2a1a49387853c02edefe54e349be94ad28bc2a3162b` |
| [`terms/promises/new-client-credit.descriptor`](terms/promises/new-client-credit.descriptor) | new-client-credit, credit_mu_per_new_client | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:b979180df7217172edf09032303310bd59c6cc6b47092a6289377c2c18067bc6` |
| [`terms/promises/price-bound.descriptor`](terms/promises/price-bound.descriptor) | price-bound, price_bounded, price_volatility | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:007d4a6f1e60d2640552909f0e292e491b5898ce2d4fd52f6f21230a41a0a691` |
| [`terms/promises/scarcity-max.descriptor`](terms/promises/scarcity-max.descriptor) | scarcity-max, scarcity_max_multiplier | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:118bfe03a012da000cbb2eb31239e148ccd953f34b852dad670e2f583c03d3bd` |
| [`terms/promises/share-cost.descriptor`](terms/promises/share-cost.descriptor) | share-cost | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:6118fb09df1e4fb07b5cab8db7ce55caf2504f04a230dc780be284625d8bf73a` |
| [`terms/promises/share-lifetime.descriptor`](terms/promises/share-lifetime.descriptor) | share-lifetime | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:503d7088c46666c9f35631e878514a258536ff20dc5ecc82a1c2a08830d71c70` |
| [`terms/promises/statement-retention.descriptor`](terms/promises/statement-retention.descriptor) | statement-retention, retention_days | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:113956dbb05a8f712347f28a7dc477b0fed210c9a8c76b51e1931ad65fc8dc10` |
| [`terms/promises/stop-notice.descriptor`](terms/promises/stop-notice.descriptor) | stop-notice, stop_grace | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:d84e9eb9da4fc3a58d95acef5c6d86e728feb9fbbd3548c00a8738fb1831087e` |
| [`terms/promises/wake-failure-grace.descriptor`](terms/promises/wake-failure-grace.descriptor) | wake-failure-grace, revive_failure_grace | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:dbdd5f1c7921edda1cda828b0592570d61afd5131bfe7d370d7e40a92a436196` |

<!-- END GENERATED -->

## 2. The descriptors to write

Each item is a descriptor that nodo needs: a thing that it implements today and must
expose in its interface or check in a service, or a thing that the contract needs.
"Today" gives where nodo implements it now (with the old `celaut_pb2`), and how it
names it: a tag, a key of the configuration, a key of `service.json`, or a formal that
the code builds with `component_formal` and that has no file yet. "New" is a thing that
nodo does not implement yet. The column "Name" is a proposal. When you write a file,
remove its row here.

### `architectures/devices/`

| Name | Today | Notes |
| --- | --- | --- |
| a family of GPUs, one for each compute capability | New. PR #649 (not merged) uses tags `pci:<vendor>:<device>+<alg>:<hash>`. `GetResourceAvailability` refuses every device (`src/gateway/iterables/resource_availability_iterable.py:52-66`). | One descriptor for each member of the family (for example one for each CUDA compute capability, or each ROCm `gfx` target). PR #649 writes the families that it can attach and test. |

### `quantities/resources/`

| Name | Value / unit | Today | Notes |
| --- | --- | --- | --- |
| (`blkio_weight`) | weight | packed, not enforced (`hotplug.py:107`) | Do not write it: nodo does not enforce it. |

### `quantities/benchmarks/`

| Name | Value / unit | Today | Notes |
| --- | --- | --- | --- |
| the percentiles to support | | New | For a score that must be stable. |

### `policies/container_init/`

| Name | Value | Today | Notes |
| --- | --- | --- | --- |
| `resume` | how a process continues after a wake | No setting: a wake starts the entrypoint on the kept disk, with no memory snapshot (`src/manager/manager.py:1376-1399`) | Q1.2. The default needs no setting. Write one only for another way. |

### `prices/node/`

All are keys of the old `Peer.rates` today (`src/utils/cost_functions/general_cost_functions.py:23-43`), with no
formal. The configuration is in MU for each hour, and the announcement for each second
(`hour // 3600`, so the announced figure is truncated).

| Name | Of / base | Today |
| --- | --- | --- |
| `connection-open` | one connection | New: listed before, but no code |

### `limits/`

nodo enforces these today with keys of its configuration, and announces none
(`Peer.limits` is never written). Write a descriptor only for a limit that a caller
must know.

| Name | Per | Today |
| --- | --- | --- |
| `reputation-pull-calls`, `reputation-pull-bytes`, `reputation-push-calls`, `reputation-push-bytes` (one client); `reputation-pull-calls-all`, `reputation-push-calls-all` (all); `reputation-proofs-per-answer` | in the formal, as in `calls` | `reputation.PULL_*`, `PUSH_*`, `MAX_OFFCHAIN_*_PER_RESPONSE`. Follow `calls`: the formal gives what is counted and `per`; the scope is the window in seconds (empty for `reputation-proofs-per-answer`). Low priority. |

### `networks/`

| Name | Value | Today | Notes |
| --- | --- | --- | --- |
| (ledger with no addresses) | | tag `bitcoin` (`networks.py:149`) | It resolves to no peers: check if it is still necessary. |

### `dependency_sources/`

| Name | Value | Today |
| --- | --- | --- |
| `registry` | the location of a registry | New. Today the node gets a service from its registry, from `StartService`, from its peers (`GetService`) and from the source-application core service (`src/core_services/source_application.py`); none is a source of a dependency. |

### `protocols/address/`

The code builds the formals of the layers with `component_formal`
(`src/identity/transport_stack.py`). The files of part 1 are the contract: the code
reads them.

| Name | Today | Notes |
| --- | --- | --- |
| `celaut-observe`, `celaut-chat` | Today Chat and Observe are RPCs inside the gateway layer | Each one is a branch of the tree with its own formal (REASON 2.8). |

### `protocols/node_gateway/`

| Name | Today | Notes |
| --- | --- | --- |
| one formal for each group of RPCs that a service uses (resources, dependencies, statements, ...) | The packer writes the full gateway stack if `service.json` has `uses_gateway: true` (`src/packers/zip_with_dockerfile.py:635-648`). The node checks the tag `celaut-gateway` only (`src/virtualizers/microvm/rootfs.py:445-459`). | S6.5. The subset check is a TODO in `rootfs.py:451-457`. |

### `contracts/payment/`

| Name | Today | Notes |
| --- | --- | --- |
| `simulated` | `src/payment_system/contracts/simulator/interface.py:11-24` | For tests only. Write it only if a test needs the file. |

### `ledgers/`

None. A reputation proof uses the ledger `ergo-mainnet` (the network only), and the
protocol `contracts/reputation/ergo-reputation-proof` (part 1).

### `signatures/schemes/`

Low priority: the API of a verifier of signatures, only for a node that verifies a peer
through a service (REASON 1.7). A client that uses a registry gets the API from the
objective.

### `schemas/`

| Name | Today | Notes |
| --- | --- | --- |
| the documents of the source files | `src/identity/protocol_schema.py:109` writes lines of structure (`schema.<name>=<num>:<cardinality>:<type>,...`) | Documents of `documents/`: `celaut.proto`, `buffer.proto`, the files of `extensions/`, the specification of the language of protobuf version 3 and of its encoding, and the specification of ASD-STE100 (`prose-language`). Write them when `celaut.proto` is frozen (`schemas/REASON.md`). |
| `service` | New | For `Service.schema`. |
| `peer`, `estimated-cost`, `start-receipt`, `tunnel-checkpoint`, `balance-statement`, `reputation-proof`, `client`, `observe-checkpoint` | Today each signed type has a text prefix (`celaut-price-offer:`, `celaut-execution-receipt:`, ...; `node_identity.py:63-91`) | One for each signed type, for `Signed.Body.context`. |
| chat entry | prefix `celaut-chat-signature:` | The contract has no type for it yet. |
