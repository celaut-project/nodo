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
| [`architectures/linux-amd64.descriptor`](architectures/linux-amd64.descriptor) | linux-amd64, linux/amd64, amd64, x86_64 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:352c57b4404b8abe1bfbf1283d11767ff5207e9fa0217106554eddf11a46b955` |
| [`architectures/linux-arm64-any-page.descriptor`](architectures/linux-arm64-any-page.descriptor) | linux-arm64-any-page, linux/arm64 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:b4e5cc0f311dc63d68e5c79e00e231d5318afc6535133f2e9674a240d42f3fda` |
| [`architectures/linux-arm64.descriptor`](architectures/linux-arm64.descriptor) | linux-arm64, linux/arm64, arm64, aarch64 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:a43be3b6543d2103e41356501737f962b621e1a9a84b92e174784a898ef5d0c7` |
| [`balance_movements/build.descriptor`](balance_movements/build.descriptor) | build | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:d7f5796d89e3e11cac7ed396f216bbd1ef724abcd36c5d05c792e563e144bdc7` |
| [`balance_movements/child-bound.descriptor`](balance_movements/child-bound.descriptor) | child-bound, child bound | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:edcf8bc2aaf1a844c7001a2d9fbd6e7bce2f2164969c2ab5e3937ddd5bfa955d` |
| [`balance_movements/child-start.descriptor`](balance_movements/child-start.descriptor) | child-start, child start | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:197903cc36fcf2c479f2516d99062a215b041202e34bf7a516ee03609a6d4a9b` |
| [`balance_movements/credit.descriptor`](balance_movements/credit.descriptor) | credit | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:da86266304b2cdd888e2eff27fd5bfb75c910cbbc8c44f48b4f2f789a5e3337e` |
| [`balance_movements/debit.descriptor`](balance_movements/debit.descriptor) | debit | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:55a2455926ff568a414997c81d695b8fcd6e388cebb8c404e044b783033664ba` |
| [`balance_movements/deposit.descriptor`](balance_movements/deposit.descriptor) | deposit | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:1a6ca2a8020409087416ead9b5cdc9a73840113086950455b3d456d50359ad51` |
| [`balance_movements/hibernate.descriptor`](balance_movements/hibernate.descriptor) | hibernate | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:c3e89ccb202d484bfeecaaedd79c31b4bc221b42af7b54bd1d06c0dc87b0d55f` |
| [`balance_movements/maintenance.descriptor`](balance_movements/maintenance.descriptor) | maintenance | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:6c4b92c54040cf6cfa9ea17ef275f10f4a8151bd1ea4b446c0084319d89dd750` |
| [`balance_movements/refund.descriptor`](balance_movements/refund.descriptor) | refund | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:903d9a5e23a25fc48dfea0522868bd529cf0280d14978ece0829d6a372d5360d` |
| [`balance_movements/resource-change.descriptor`](balance_movements/resource-change.descriptor) | resource-change, resource change | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:cf5c6dd6f65b676783dfc138ccbe77f2e34ef399763e65606e9cbf9eec00f0e5` |
| [`balance_movements/start.descriptor`](balance_movements/start.descriptor) | start | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:9301c5a23674a0975ef7f734102449f610115d3d0ba904a7bb8bee64c48ae8a7` |
| [`balance_movements/statement-query.descriptor`](balance_movements/statement-query.descriptor) | statement-query, statement query | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:8e93acabc3931974a81f78f6c488c89c91170d9e77e12ff901a993ab46de8ade` |
| [`balance_movements/stop.descriptor`](balance_movements/stop.descriptor) | stop | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:e53bd82f8f0f5c6ea37d56de7f1d26f9de96478010748e4511ffc95a04bd6ada` |
| [`balance_movements/top-up.descriptor`](balance_movements/top-up.descriptor) | top-up, top up | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:8c37fe9fcbcbbaa64dc04a017aee8ae5445e112fc51c6b2b3fba9686de13b645` |
| [`balance_movements/tunnel.descriptor`](balance_movements/tunnel.descriptor) | tunnel | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:03c8ea1df2dc5b2de081bf862be97b71d3d0f7588a5c288bdf1a32cabc051873` |
| [`balance_movements/wake.descriptor`](balance_movements/wake.descriptor) | wake | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:94a2e4ffd87d1f8aca3c83c60a205cf91fe4e60198211ad6b03a2032175f7b68` |
| [`balance_movements/withdrawal.descriptor`](balance_movements/withdrawal.descriptor) | withdrawal | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:1eb4a441e1e92eed26643dad62a76e613c8e2ddeb3e8dfb25a16b8b1f149a0c9` |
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
| [`concepts/armv8.0-a.descriptor`](concepts/armv8.0-a.descriptor) | armv8.0-a, aarch64-baseline | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:565b4d478adc8b9811c14d55bd54dd974f02b20405c433d252a1172b27438798` |
| [`concepts/bitcoin-proof-of-work.descriptor`](concepts/bitcoin-proof-of-work.descriptor) | bitcoin-proof-of-work, sha256d-pow | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:92a85d14aa26f036dd2ba023e0052bbf5180b843f2be9b817085a9beb2062198` |
| [`concepts/block-device.descriptor`](concepts/block-device.descriptor) | block-device, disk | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:5853aa2e2685cc80da7fc16506c718e6d3d6804d63fe209bf0d6f3e74801f77b` |
| [`concepts/core.descriptor`](concepts/core.descriptor) | core, virtual cpu | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:f7892263cba76d5d9412c4cff1b7473e8ac07ec08c0d050a1ce921abb3ebb9b1` |
| [`concepts/ergo-proof-of-work.descriptor`](concepts/ergo-proof-of-work.descriptor) | ergo-proof-of-work, autolykos2 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:eb2b2f982584cf395a4fe14ff9fd3bff4494b6cc4cb06935cf5a7b842d12a5f6` |
| [`concepts/linux-kernel-image-arm64.descriptor`](concepts/linux-kernel-image-arm64.descriptor) | linux-kernel-image-arm64, image | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:694f61b35fcd22bda3dec550d863541280a248ff4a031cb8a14746d140ecb6ff` |
| [`concepts/linux-kernel-image-x86-64.descriptor`](concepts/linux-kernel-image-x86-64.descriptor) | linux-kernel-image-x86-64, bzimage | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:cd8ae1fa5ec2f4c2d6059e5f1e73697fd0582dfd01b29a82a550e7e208cf3c60` |
| [`concepts/linux-syscalls-aarch64.descriptor`](concepts/linux-syscalls-aarch64.descriptor) | linux-syscalls-aarch64 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:a2aac6ee2402d9a61ca365e9ae923801582a2a4c7b58a32e484868bc44d41bc2` |
| [`concepts/linux-syscalls-x86-64.descriptor`](concepts/linux-syscalls-x86-64.descriptor) | linux-syscalls-x86-64 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:4df431a2204995db1e3da159a5b9e1dab72e458f1b0bfd9ba6b51c858d848433` |
| [`concepts/pci-function-id.descriptor`](concepts/pci-function-id.descriptor) | pci-function-id, pci-id | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:020d1671dd4e5c5592022a6c6e9935c61fb754b3e01929d3bfcd0f8a48d348cc` |
| [`concepts/ram.descriptor`](concepts/ram.descriptor) | ram, memory | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:84c9559639c0b7c8f2d3ec7f0e0d76d8d84be6fa75285c2cadf515d3528f8e23` |
| [`concepts/usb-device-id.descriptor`](concepts/usb-device-id.descriptor) | usb-device-id, usb-id | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:1c6ffadbce298c92a956fe0fe785f1bc403efd5811c5e80598c1d79865758fe7` |
| [`concepts/utc.descriptor`](concepts/utc.descriptor) | utc, coordinated universal time | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:78c124673d21319d8ad081a85143d6d78743149953c584dfe693d311265e4ef4` |
| [`concepts/utf-8.descriptor`](concepts/utf-8.descriptor) | utf-8 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:92554d6dd5ce44d58d7429808d973a46609907ab60c6df651be675bd0579a876` |
| [`concepts/virtual-machine.descriptor`](concepts/virtual-machine.descriptor) | virtual-machine, guest | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:de3139bb20718f44b8b52b71860a351d40fd1b9196f1f87049dcaed24f07c2b8` |
| [`concepts/x86-64-v1.descriptor`](concepts/x86-64-v1.descriptor) | x86-64-v1 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:4e78fa206183b4d3e85193615b5df06487fc0b656a80ff9473e81363b5c43e26` |
| [`contracts/payment/bitcoin-p2wpkh.descriptor`](contracts/payment/bitcoin-p2wpkh.descriptor) | bitcoin-p2wpkh | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:7d8b4bb9b243ab992a769baaf207b02771ae8284b33116b57ce4dc1f7cf36404` |
| [`contracts/payment/ergo-p2pk.descriptor`](contracts/payment/ergo-p2pk.descriptor) | ergo-p2pk | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:c09c3f4c85b98e8969b6c6c7773137afb8057bf5b1287c5d65e5998dd3c0d669` |
| [`contracts/reputation/ergo-reputation-proof.descriptor`](contracts/reputation/ergo-reputation-proof.descriptor) | ergo-reputation-proof, reputation proof | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:cf38964c2dc8564ebd39a7d197654d759154b3f847e29986a7754e7618ccb971` |
| [`dependency_sources/service-file.descriptor`](dependency_sources/service-file.descriptor) | service-file, on_filesystem | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:17b3380978fdb4462676b04650ae866a9f7bfa9a2829f33269a86b3e4d734a58` |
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
| [`environment_formats/any.descriptor`](environment_formats/any.descriptor) | any, text | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:056ee2e8a60ee5ed0b444e7cd58367c6f51fc0c3859bfb96ceb84912f85b8fd6` |
| [`facts/architecture_resources/device-id.descriptor`](facts/architecture_resources/device-id.descriptor) | device-id | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:f20ec3266ab888dd1e4e0acc061e866cff8e41416994912cf712d77fc7f99a29` |
| [`facts/architecture_resources/device-links.descriptor`](facts/architecture_resources/device-links.descriptor) | device-links, nvlink | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:93505111e042eec3b2f667d1c73ee77e91e825558d51f51a69553e9115092be0` |
| [`facts/architecture_resources/device-place.descriptor`](facts/architecture_resources/device-place.descriptor) | device-place, location | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:3a3ad24e86c1e394a7a49ffba4ce483c876e23cfcda843054d5aff2f9567a4ae` |
| [`facts/architecture_resources/pci-model.descriptor`](facts/architecture_resources/pci-model.descriptor) | pci-model, pci | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:8ba0c3cecd3dfdba5d733240482ce1c339e4762f5fc0eba9697ac44ca9e76b51` |
| [`facts/architecture_resources/usb-model.descriptor`](facts/architecture_resources/usb-model.descriptor) | usb-model, usb | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:9a427b63aae9a22ea013f6d45d246fa940ff201e1f535db6bdf6868e04927d90` |
| [`facts/start_receipt/device-models.descriptor`](facts/start_receipt/device-models.descriptor) | device-models | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:837791e10c61a9968be5f56709418ea325f39d8f0fc7c489ccae86c83bd2529a` |
| [`facts/start_receipt/guest-kernel.descriptor`](facts/start_receipt/guest-kernel.descriptor) | guest-kernel, kernel | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:4fbe0e0637635c4107b0e0353c3a50412c682b4632d6e34fe992eb793fcce79f` |
| [`facts/uri/address-expiry.descriptor`](facts/uri/address-expiry.descriptor) | address-expiry, expiry | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:2c122565bad564f2a187e35db0aa82d35bcc606e4aaaf19718579fbc65a958f8` |
| [`fault_reasons/instance-hibernated-unannounced.descriptor`](fault_reasons/instance-hibernated-unannounced.descriptor) | instance-hibernated-unannounced, instance_hibernated_unannounced | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:8876bc3d98f61faafae4bb98f2282af683398ef8f3ecf88e12dac58c33da8168` |
| [`fault_reasons/instance-stopped-unannounced.descriptor`](fault_reasons/instance-stopped-unannounced.descriptor) | instance-stopped-unannounced, instance_stopped_unannounced | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:0c6b29bc43c1ff1f51a5efb7fea6e5cc2d1b320bd79dc876d5233557560222f2` |
| [`fault_reasons/killed-with-mu.descriptor`](fault_reasons/killed-with-mu.descriptor) | killed-with-mu, killed_with_mu | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:789ae0393b5180842398949e4cfaf7cf4f76a3f6f594f57a405f407b1bda6fc7` |
| [`fault_reasons/maintenance-overcharged.descriptor`](fault_reasons/maintenance-overcharged.descriptor) | maintenance-overcharged, maintenance_overcharged | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:7c07c104d795b1de32616b35841c22fd6ebfd34d8855e620516b3fb1502266bd` |
| [`fault_reasons/maintenance-while-unreachable.descriptor`](fault_reasons/maintenance-while-unreachable.descriptor) | maintenance-while-unreachable, maintenance_while_unreachable | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:b786bcb21bda8c311a1d5714853d4927fb3115895c721c222818b212862e9acd` |
| [`fault_reasons/statement-contradicts-receipt.descriptor`](fault_reasons/statement-contradicts-receipt.descriptor) | statement-contradicts-receipt, statement_contradicts_receipt | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:ebe281026a067a51966caa623b1d221758f2e7e5348a2834d378bdb2d3290f11` |
| [`fault_reasons/statement-inconsistent.descriptor`](fault_reasons/statement-inconsistent.descriptor) | statement-inconsistent, statement_inconsistent | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:fae6d295b3a1b32ccf45fa33caa4f76d9c13c352a0037d8f4b1b8d2e0c0427b5` |
| [`fault_reasons/statement-overcharged.descriptor`](fault_reasons/statement-overcharged.descriptor) | statement-overcharged, statement_overcharged | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:be5185971d1c84f05051380c442972deea37798517ac7f1e6c72dd33ecf68936` |
| [`ledgers/bitcoin-mainnet.descriptor`](ledgers/bitcoin-mainnet.descriptor) | bitcoin-mainnet | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:93cd80b91257445801c7e9c455e8a1ffdf8458090df837dc7e810dd1f33dd2a7` |
| [`ledgers/bitcoin-regtest.descriptor`](ledgers/bitcoin-regtest.descriptor) | bitcoin-regtest | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:976341aed108e4f390578c3498cdea64b88dfbb64975caeb90c1355d94427fdc` |
| [`ledgers/bitcoin-signet.descriptor`](ledgers/bitcoin-signet.descriptor) | bitcoin-signet | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:f505f6e1e01cd0dea9458ee12367495cb937e8aa9a687455a82d97c45a9b1def` |
| [`ledgers/bitcoin-testnet.descriptor`](ledgers/bitcoin-testnet.descriptor) | bitcoin-testnet | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:122935fce4439f287145a8efa9bf80b293e8d6e24123ee33b95181af72884afb` |
| [`ledgers/ergo-mainnet.descriptor`](ledgers/ergo-mainnet.descriptor) | ergo-mainnet | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:0939e074d2f0b83653b97474e36662739d28f32a5a00a4d5bc5834c2aba084ae` |
| [`lexicons/technical-english-core.descriptor`](lexicons/technical-english-core.descriptor) | lexicon | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:db13af7f5a52535ff4978090790f4a6c8ff6d03a12f2f4ba67e15748db85e6f4` |
| [`limits/calls.descriptor`](limits/calls.descriptor) | calls, rate limit | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:f55db58e3b010c0be64be148e3406ecc012561dbcb91ea5589a1b485c2fb7c4f` |
| [`limits/chat-message-bytes.descriptor`](limits/chat-message-bytes.descriptor) | chat-message-bytes | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:e21d4fd6f4f7b1787acea3c47d9d27683186703edd9cf9ee5b68a242d3bba6a2` |
| [`limits/chat-stored.descriptor`](limits/chat-stored.descriptor) | chat-stored | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:4bdc088e41e433f08a0bd3c32f87d1a90ca5d0ffebb8b47ddf44998a5d07eceb` |
| [`limits/descendant-accounts.descriptor`](limits/descendant-accounts.descriptor) | descendant-accounts | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:afa4094b23739d617982e8b7971c106a75181012677fbef3c6c12fbfe5a2cfda` |
| [`limits/descendant-depth.descriptor`](limits/descendant-depth.descriptor) | descendant-depth | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:0f3b02bb4df3d646f278f11f6a049ee607c23189f20fbcb54d6984a6033acb6e` |
| [`limits/hibernated-disk.descriptor`](limits/hibernated-disk.descriptor) | hibernated-disk | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:3d7234e3fc675838cb360ecaecfe0bb0e523288f92a5d5fc63492f567fecb3cb` |
| [`limits/hibernated-instances.descriptor`](limits/hibernated-instances.descriptor) | hibernated-instances | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:35806ec6c68f33ee1bfdf62bd47c75b123523ddecb21f4b1091cfd8a9154ed2f` |
| [`limits/network-bytes-per-day.descriptor`](limits/network-bytes-per-day.descriptor) | network-bytes-per-day | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:c5d877309bef1676b326c0343b950192ba84b61a2e86720d2cef4ad057c56ce6` |
| [`limits/network-rate.descriptor`](limits/network-rate.descriptor) | network-rate | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:1b5a81a579a92d4a52fb5b8b2aa78ccd62a38f745d63ee45a93fbfecb2babcb1` |
| [`limits/recursion-hops.descriptor`](limits/recursion-hops.descriptor) | recursion-hops | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:e4972d844076aac154f5d61d6990230af974c320f9947e12554ca5df3dbad6f7` |
| [`networks/all-addresses.descriptor`](networks/all-addresses.descriptor) | all-addresses, *, internet | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:3a50eb1e3d6def6d5a2e285d80db5c459e7afc247c86adcd0530655a8efa8521` |
| [`networks/celaut-instances.descriptor`](networks/celaut-instances.descriptor) | celaut-instances | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:5967619036a4c86e819533a9aa837d62984cd81e563a77b68148c779db717bda` |
| [`networks/host-name.descriptor`](networks/host-name.descriptor) | host-name, domain, dns | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:9406019f201990607b955f158f38c4a1ddcc835a46a067b5d252d5c6de14b546` |
| [`networks/proof-of-work.descriptor`](networks/proof-of-work.descriptor) | proof-of-work, pow | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:380d62fd3a45c8c276413a5ac81834e949c46af8af0e20efd7c4998f743b2124` |
| [`opinion_types/celaut-node-fault.descriptor`](opinion_types/celaut-node-fault.descriptor) | celaut-node-fault, fault report | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:e489eeec5fb4c85a014c9ad7a25af020dc4e47ebc8bd481f8090a8391ee89b4c` |
| [`opinion_types/celaut-node-locator.descriptor`](opinion_types/celaut-node-locator.descriptor) | celaut-node-locator, locator, peer source | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:93f422ccf0b8f79481bfbdca06cb14460a3efd5f605ff3a02774af771b19dfa7` |
| [`opinion_types/celaut-node.descriptor`](opinion_types/celaut-node.descriptor) | celaut-node, node | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:97aa92602d33eff001218c86775b9ab1a876446d108cf1aca6a9f7de37b2150c` |
| [`opinion_types/descriptor-subset.descriptor`](opinion_types/descriptor-subset.descriptor) | descriptor-subset, subset | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:6fc1370712c6d419aba8a349d1d1f40564264489794030f28dfc70bd7728e4fd` |
| [`opinion_types/descriptor-synonym.descriptor`](opinion_types/descriptor-synonym.descriptor) | descriptor-synonym, synonym | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:a4232bcfcad4b0ad5012b08994e53cb077ea707ab1c9ec5117bbcdc5b628f1d3` |
| [`opinion_types/plain-text.descriptor`](opinion_types/plain-text.descriptor) | plain-text, text | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:ddabdba43631c6bce1e8c6fae7b15fbfca2ff9d36b7b880728f53cc2f167c6ec` |
| [`policies/api_slot/access.descriptor`](policies/api_slot/access.descriptor) | access | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:972385f3894a989c63cf2a9887feb31b6cbe7cbb0bdb89fec78cb5e4c9ebc625` |
| [`policies/api_slot/tunnel_auth.descriptor`](policies/api_slot/tunnel_auth.descriptor) | tunnel_auth | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:b85649e26444197503da999035d0edc7cb1dd01c5933009148a83f164bf4deb3` |
| [`policies/api_slot/wake.descriptor`](policies/api_slot/wake.descriptor) | wake | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:49a7a95b3e7d49ed8ca42aff52e0435c7a9d91ff9fee21f790c42662afd37982` |
| [`policies/balance_statement_request/remaining-hops.descriptor`](policies/balance_statement_request/remaining-hops.descriptor) | remaining-hops, hops | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:d5dbdd2d8aeb6269d9099777b32df88152661a3b5745a5d0af50bce522556a85` |
| [`policies/configuration/device-selection.descriptor`](policies/configuration/device-selection.descriptor) | device-selection | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:af984cb4c4cd1192b92f81522fb687b2319566cc3cfae09c8975bd97892720ad` |
| [`policies/configuration/instance-name.descriptor`](policies/configuration/instance-name.descriptor) | instance-name | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:0b62b0c3fcbfe09418693cbc9dea4dbaa9943f37612e96d1d030de591fc9e97a` |
| [`policies/container_init/config-file.descriptor`](policies/container_init/config-file.descriptor) | config-file, configuration file, __config__ | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:6418d740e553704ea0d06e53dba092d3b241011390e3723a0c615c4d83ff411c` |
| [`policies/container_init/guest-kernel.descriptor`](policies/container_init/guest-kernel.descriptor) | guest-kernel, kernel | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:b2e169c238580d52ea23908635a20a8e675b36accb0522ec8a8c8ac3e2e2d043` |
| [`policies/container_init/notice.descriptor`](policies/container_init/notice.descriptor) | notice, stop notice, hibernate notice | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:340a01dd1f841703d8b565b29744b0143f9460e75c945fc2ec856149e477f0db` |
| [`policies/device/attach.descriptor`](policies/device/attach.descriptor) | attach | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:78ec90804f0ee68652afba327c7a69fd15607aa6a702bb00ea5f95f2aa973fb4` |
| [`policies/device/bitstream.descriptor`](policies/device/bitstream.descriptor) | bitstream, fpga | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:ca04d963e873cf3891b6587f62fff9806973a9958337dc9e4b099c7bf2a1b712` |
| [`policies/device/detach-notice.descriptor`](policies/device/detach-notice.descriptor) | detach-notice | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:b6bfab88e5b8a8e4ef532ae224cc50e983f3f0db0b6b1ef771eb602de561537d` |
| [`policies/device/link.descriptor`](policies/device/link.descriptor) | link | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:60365d8c1a28a4a3273d017989304803ebacceb4012df92d10b8c1158c4ee9f7` |
| [`policies/filesystem_entry/share.descriptor`](policies/filesystem_entry/share.descriptor) | share | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:f60509cd33910c8836910c96cc5b1bdc9a065e06dd2830b303dd147637fbe38e` |
| [`policies/filesystem_root/entry_metadata.descriptor`](policies/filesystem_root/entry_metadata.descriptor) | entry_metadata | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:ed8906461868eac30cb811be1ee0a69be83dccb4d7141b907bb8eecde04c4384` |
| [`policies/filesystem_root/read_mode.descriptor`](policies/filesystem_root/read_mode.descriptor) | read_mode | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:998278b95ccc0600fbb00e289f0a5be02fe3c61d35042b79789a81ad80e718ea` |
| [`policies/network/template.descriptor`](policies/network/template.descriptor) | template | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:67d9790f782bda3134be3aa2a4c644fca04b7e303240d019510a13950acac13b` |
| [`policies/recursion_guard/remaining-hops.descriptor`](policies/recursion_guard/remaining-hops.descriptor) | remaining-hops, hops | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:d5dbdd2d8aeb6269d9099777b32df88152661a3b5745a5d0af50bce522556a85` |
| [`policies/tunnel_request/receipts.descriptor`](policies/tunnel_request/receipts.descriptor) | receipts, tunnel receipts, checkpoints | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:61b23ea704ce4b84f2564d358c1ada3c5f22e264dbd6a52ed4c5c506b23e4453` |
| [`policies/tunnel_request/remaining-hops.descriptor`](policies/tunnel_request/remaining-hops.descriptor) | remaining-hops, hops | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:d5dbdd2d8aeb6269d9099777b32df88152661a3b5745a5d0af50bce522556a85` |
| [`prices/node/build.descriptor`](prices/node/build.descriptor) | build, build_mu | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:dbc92466cbd88f56d3c6ec2213d46a380be5c2864a0cd7974b3c569a076f3b9c` |
| [`prices/node/cpu-time.descriptor`](prices/node/cpu-time.descriptor) | cpu-time, cpu_mu_per_vcpu_hour | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:8b264b1bfc752302cf907a5ce44600a807188e38379c592c150c6fe6baaca5d5` |
| [`prices/node/device-time.descriptor`](prices/node/device-time.descriptor) | device-time | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:3195cbd964432fa5bb7c5560fbd57c12d43f3be981fd2131a4186da33fe1aecf` |
| [`prices/node/disk-time.descriptor`](prices/node/disk-time.descriptor) | disk-time, disk_mu_per_gib_hour | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:ffe43aa198f485e428b5d93710317e8da3263706c528c7c10d1f2b31c4695d6e` |
| [`prices/node/kept-state.descriptor`](prices/node/kept-state.descriptor) | kept-state, hibernated disk | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:1361958efeada91a53862ac502efe977526c74e54c2fbac6965958c8e6edf63b` |
| [`prices/node/memory-time.descriptor`](prices/node/memory-time.descriptor) | memory-time, ram_mu_per_gib_hour | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:e6aabe988b63bf5bf8938a142c9ab0dc62b59d3cb0dc65f14d2473b8eb61d438` |
| [`prices/node/modify-resources.descriptor`](prices/node/modify-resources.descriptor) | modify-resources, modify_resources_mu | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:edce7621d8b82a9c6e0a0a6df6b655e8f167d6ef4e646c6e355ba6b93dcff40e` |
| [`prices/node/network-bytes.descriptor`](prices/node/network-bytes.descriptor) | network-bytes, net_mu_per_gib | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:42b5b8550c586904d607d2702cf654083206cca244328f3cb85455fe14a0926e` |
| [`prices/node/statement-query.descriptor`](prices/node/statement-query.descriptor) | statement-query, statement_query_mu | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:1724a6b85538c375b0db1f5cd6ccb8a273c089dd92aaa969d14f52b0176e6375` |
| [`prices/node/statement-row.descriptor`](prices/node/statement-row.descriptor) | statement-row, statement_row_mu | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:aa13e703bfcd8729e5268c2bd4183a1ca7c4a961f8adabeffd7a1c6d183a051b` |
| [`prices/node/tunnel-open.descriptor`](prices/node/tunnel-open.descriptor) | tunnel-open, tunnel_open_mu | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:0c1e5858071935419e2410aab1b777a0a3a3cfb2fa1ed92d9a0d1172f5e4da8c` |
| [`prices/service/call.descriptor`](prices/service/call.descriptor) | call, mu_per_call | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:f13048d89b6071fc0e5317dc62cfeadead6c2261ee0dca091f0dc7ab31d3c5c8` |
| [`prices/service/unlimited-hour.descriptor`](prices/service/unlimited-hour.descriptor) | unlimited-hour, mu_per_hour | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:9bcf6171052fb40283af27d8648936cca3bd883197e9d34aa69cd497d9b5854c` |
| [`proof_of_work/blake2b-trailing-zeros.descriptor`](proof_of_work/blake2b-trailing-zeros.descriptor) | blake2b-trailing-zeros, blake2b | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:70212ab2780d4c0c353766ad4944aeb6ab94bb7545fbab13985ca186967a3105` |
| [`proof_of_work/leading-zero-bits.descriptor`](proof_of_work/leading-zero-bits.descriptor) | leading-zero-bits | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:a574962ac5fa7244f71a903be76ba92a1b47a1cb034f225bc1517999eac91d74` |
| [`protocols/address/bee-rpc.descriptor`](protocols/address/bee-rpc.descriptor) | bee-rpc | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:ab201ed561f27f25e8f91c7e0283ac9f475309891b55af880ca57d9a0e9ff217` |
| [`protocols/address/celaut-gateway.descriptor`](protocols/address/celaut-gateway.descriptor) | celaut-gateway | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:17bfb3fa7d4d8c677e056b7e9110f3586f7644593f90221ecfe938b093a66e23` |
| [`protocols/address/ergo-p2p.descriptor`](protocols/address/ergo-p2p.descriptor) | ergo-p2p | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:cfeab7ce058c14cf8f7813b58a593c585c9af2637c33ab19b0c56a4b7cd8b47b` |
| [`protocols/address/ergo-rest.descriptor`](protocols/address/ergo-rest.descriptor) | ergo-rest | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:968e407a80b7fe1332f4446fcf8c816a394d4c7e3cca52671b7514e5761dbccc` |
| [`protocols/address/grpc.descriptor`](protocols/address/grpc.descriptor) | grpc | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:223a92bf63dadccb78bf8b191520548df20628bb42d536283bcb1aaaaca4e7f2` |
| [`protocols/address/http2.descriptor`](protocols/address/http2.descriptor) | http2 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:e292e42e250297e920139001473a55bd0f9c8bb126f670f0e6168ba172e9da5d` |
| [`protocols/address/tcp.descriptor`](protocols/address/tcp.descriptor) | tcp | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:1cdb4b5744a754956f206ed4641d331615e5b5b71578942e93e017a7e9d8b6c0` |
| [`protocols/address/tls.descriptor`](protocols/address/tls.descriptor) | tls | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:5cd7a3b0821da0728cabfd240b3ac7113149c6622938db340511e2fba8cea388` |
| [`protocols/address/tor-onion-v3.descriptor`](protocols/address/tor-onion-v3.descriptor) | tor-onion-v3 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:a708cd1a3caeea8d725c63a803b812d95509134a8dbe605ca343ebf74e3add70` |
| [`protocols/address/udp.descriptor`](protocols/address/udp.descriptor) | udp | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:e14c77a150b0f5063f7c1434b8fd36fb303f03ac0ae86da5c32d59e0d997807c` |
| [`quantities/benchmarks/float-ops.descriptor`](quantities/benchmarks/float-ops.descriptor) | float-ops, flt_ops_per_sec | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:3e29492a7253aa90b21568bbce435a2f147de1d405c674642b7963f91fc8a0a6` |
| [`quantities/benchmarks/int-ops.descriptor`](quantities/benchmarks/int-ops.descriptor) | int-ops, int_ops_per_sec | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:41e9a40edd2df6a436dbea50baf3705828034ccaa580c34f90bd745fc6752a38` |
| [`quantities/benchmarks/memory-bandwidth-1gib.descriptor`](quantities/benchmarks/memory-bandwidth-1gib.descriptor) | memory-bandwidth-1gib, mem_bandwidth_1gib_bytes_per_sec | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:350ecceffe97c9fe795515406e8b982ebc301a8b5e557eee6713d8fa5e3902fa` |
| [`quantities/benchmarks/memory-bandwidth-256mib.descriptor`](quantities/benchmarks/memory-bandwidth-256mib.descriptor) | memory-bandwidth-256mib, mem_bandwidth_256mib_bytes_per_sec | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:26d5594f6da3cedb9284590ebf6cd6db040e641772b8289ccc77a430f1d7d7d0` |
| [`quantities/benchmarks/memory-bandwidth-64mib.descriptor`](quantities/benchmarks/memory-bandwidth-64mib.descriptor) | memory-bandwidth-64mib, mem_bandwidth_64mib_bytes_per_sec | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:ce4b3d62b997a7ed2338234b67c43c0f0929da6eb30c6edded235721a78350b8` |
| [`quantities/benchmarks/sha256-hashes.descriptor`](quantities/benchmarks/sha256-hashes.descriptor) | sha256-hashes, sha256_hashes_per_sec | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:68dc186e8c42e64eb0f67d31b8cdaa2da5bdede870168259e1e622667cda133e` |
| [`quantities/resources/cpu.descriptor`](quantities/resources/cpu.descriptor) | cpu, vcpu, cores | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:9d2002a5e35687e7a43a337e82f5ad2e3e10b12161536dd253a1fa7462a13c08` |
| [`quantities/resources/device-memory.descriptor`](quantities/resources/device-memory.descriptor) | device-memory, vram | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:a28e3e8ea8544f960b8e2347f2d5f4a1ee2468cd8c4b70ca7613125587c485b9` |
| [`quantities/resources/disk.descriptor`](quantities/resources/disk.descriptor) | disk, disk space, root filesystem | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:5185d615929d209fc5c747fb680b2fb103394e76126c2d4e49b554226e8ef815` |
| [`quantities/resources/memory.descriptor`](quantities/resources/memory.descriptor) | memory, ram | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:9eabd68ef9b140381adae166a98c1f5ca39ae29f36e499fb05123808dee27d14` |
| [`signatures/schemes/ed25519.descriptor`](signatures/schemes/ed25519.descriptor) | ed25519 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:90f61cbd996dcd62287a51dc423df9d508bd9a04e86563efc4ea20d95163ef70` |
| [`terms/conditions/closed-growth.descriptor`](terms/conditions/closed-growth.descriptor) | closed-growth | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:53c22a95ba4354d61462aed05df62a884e553df519fc51b1537e671c075a8fe8` |
| [`terms/conditions/disk-over-at-most.descriptor`](terms/conditions/disk-over-at-most.descriptor) | disk-over-at-most | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:bd9de9a9e317d8401c8fc7c8fe9e0ec789f6616db83978b337a1a361b1081de6` |
| [`terms/conditions/hibernated-reclaim.descriptor`](terms/conditions/hibernated-reclaim.descriptor) | hibernated-reclaim | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:22f0bba1e220eb20959e317572279717a69e344aa119d53fcdb11f63b21355e3` |
| [`terms/conditions/on-close.descriptor`](terms/conditions/on-close.descriptor) | on-close, on_close | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:a007eb890b0928f4b43ff7cee2da41a8d3114c5c55823b36c3b87a980d9edb7a` |
| [`terms/conditions/scarcity-curve.descriptor`](terms/conditions/scarcity-curve.descriptor) | scarcity-curve, scarcity_curve | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:6fc14c7e822c6b8913fab0d60ad6021006935e4fa57d7e903d370ff03e233363` |
| [`terms/conditions/schedule.descriptor`](terms/conditions/schedule.descriptor) | schedule, activity window | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:af6af24e58e660d8ab4d889d0c82546ff802cb967cd76f9d47da27a4c484c380` |
| [`terms/promises/device-wipe.descriptor`](terms/promises/device-wipe.descriptor) | device-wipe | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:7485c11ae8dec7e534315ef3df7f7f46d3723a3ad85bdf5462d76866e69bf5de` |
| [`terms/promises/free-below-load.descriptor`](terms/promises/free-below-load.descriptor) | free-below-load, free_while_scarcity_below | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:8ae40af0622c77e6cd7d512400698c9a9e2106381b6d4be69e11ab85a115260c` |
| [`terms/promises/hibernated-grace.descriptor`](terms/promises/hibernated-grace.descriptor) | hibernated-grace, suspended_grace | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:afc3f5da5c927cc111c36b2240ca2ad76c782f5f4c266ac3605bc029b64d79fc` |
| [`terms/promises/launch-load.descriptor`](terms/promises/launch-load.descriptor) | launch-load, launch_scarcity | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:b175dfaf0cdd86910d2636a701be5f37ad91596f7239366ae3e91b4e2634746d` |
| [`terms/promises/new-client-credit.descriptor`](terms/promises/new-client-credit.descriptor) | new-client-credit, credit_mu_per_new_client | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:0527125952d0f0091b2bdfef0cdf871b4ecf637f1eab4f97bbd11581dcb72733` |
| [`terms/promises/price-bound.descriptor`](terms/promises/price-bound.descriptor) | price-bound, price_bounded, price_volatility | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:7774d1056a74f3877a028402b7259db07932def050a7d138f634c39fcf315b59` |
| [`terms/promises/scarcity-max.descriptor`](terms/promises/scarcity-max.descriptor) | scarcity-max, scarcity_max_multiplier | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:1d14dff9fa351fba47946cf43889d6dbe9ea54c786c7efbb4a93a0d1d9cff81e` |
| [`terms/promises/share-cost.descriptor`](terms/promises/share-cost.descriptor) | share-cost | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:d3f165c9b198c8f7d95ac552235de25921e66f70aab400d6c88afccd7bc1da81` |
| [`terms/promises/share-lifetime.descriptor`](terms/promises/share-lifetime.descriptor) | share-lifetime | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:9ce533eb47a53470269b551dbecbb8756cdefbb487c8250a85b5d2f28ca3760b` |
| [`terms/promises/statement-retention.descriptor`](terms/promises/statement-retention.descriptor) | statement-retention, retention_days | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:bfb05f089b7a8cb6b14f5db04db9d4d36f5d41b710b861e0ef55ab15f83653f9` |
| [`terms/promises/stop-notice.descriptor`](terms/promises/stop-notice.descriptor) | stop-notice, stop_grace | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:66efa917c4a9ce7333f8d99c489e161d30fd06cdcf43d4af3202e1b47dd6fa23` |
| [`terms/promises/wake-failure-grace.descriptor`](terms/promises/wake-failure-grace.descriptor) | wake-failure-grace, revive_failure_grace | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:cfab75960e0fee28744f9002e82bf0bc344e66cb9a0596b8579ab3b40cc1df07` |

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
