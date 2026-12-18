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
| [`architectures/linux-amd64.descriptor`](architectures/linux-amd64.descriptor) | linux-amd64, linux/amd64, amd64, x86_64 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:a08238cdbcba7c76d1f6345002acebb9637fb594c1d3fa171ef0d6e5faff8d11` |
| [`architectures/linux-arm64-any-page.descriptor`](architectures/linux-arm64-any-page.descriptor) | linux-arm64-any-page, linux/arm64 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:82f4016e9423ec108a71ce43ea96a6a3cf4364180f371f5052f7f7008c70563a` |
| [`architectures/linux-arm64.descriptor`](architectures/linux-arm64.descriptor) | linux-arm64, linux/arm64, arm64, aarch64 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:0f71bf2e82f3c4e764000486cca51295c09024510d1acb8e0be18ec4abf0e54a` |
| [`balance_movements/build.descriptor`](balance_movements/build.descriptor) | build | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:70a99c4472c80ccae1d7cba25151729a3ca6dbddca795934199a21d30bf529aa` |
| [`balance_movements/child-bound.descriptor`](balance_movements/child-bound.descriptor) | child-bound, child bound | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:3a612cdce9285a043f9cd5bc0b41df35eb6a82df9fe2baaa8280ec397bdc3b3c` |
| [`balance_movements/child-start.descriptor`](balance_movements/child-start.descriptor) | child-start, child start | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:084201eb4bb9520b76fe292c0666dcea025a58c713071f80c7030182809dabdc` |
| [`balance_movements/credit.descriptor`](balance_movements/credit.descriptor) | credit | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:a5b21df7a9da03ead9d2d96f58d3ad9ea21737dd3109d17c4958a044145d4435` |
| [`balance_movements/debit.descriptor`](balance_movements/debit.descriptor) | debit | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:58d17bca300026b70aef3f18e308f9d53568bdeac9412e6c940ceee3b00ecd27` |
| [`balance_movements/deposit.descriptor`](balance_movements/deposit.descriptor) | deposit | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:f4ecc44e57053ffa571deae52741707dacf46ccfc0daa4c9f5ee5740014c39cf` |
| [`balance_movements/hibernate.descriptor`](balance_movements/hibernate.descriptor) | hibernate | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:59b363759bdc8e0ef8938674c43c79ef4eee5bf3c7f6cb4481f5a6fc2b711dbc` |
| [`balance_movements/maintenance.descriptor`](balance_movements/maintenance.descriptor) | maintenance | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:914a1d2f386583569a960f46bc28315d038b30eac939777493335fcc9f0248b0` |
| [`balance_movements/refund.descriptor`](balance_movements/refund.descriptor) | refund | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:29ed9f310e48619ce73cfd43a4e363b4049826902c537bbb7299f8405f77fb0b` |
| [`balance_movements/resource-change.descriptor`](balance_movements/resource-change.descriptor) | resource-change, resource change | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:11569683941f174682f67d3223013f2d7a93b1dfe9f9749eff445922faff7ff5` |
| [`balance_movements/start.descriptor`](balance_movements/start.descriptor) | start | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:cf95839f071ad049c4029bd41e155a8f2fb31d8d408a2d2dfdc9fd6fa1276d88` |
| [`balance_movements/statement-query.descriptor`](balance_movements/statement-query.descriptor) | statement-query, statement query | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:fb3a1927ecd4db42049634006ff4152103152e9678090fc78499cc37677fd596` |
| [`balance_movements/stop.descriptor`](balance_movements/stop.descriptor) | stop | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:ea5ccb37e8c639f82adee343c2a7d4130a919f401f6b76cc0bd48a3af14daf20` |
| [`balance_movements/top-up.descriptor`](balance_movements/top-up.descriptor) | top-up, top up | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:f7922f10346778a07a6a9261b66a6ac63eec4cf9d15cddd646b15982ba5e4daa` |
| [`balance_movements/tunnel.descriptor`](balance_movements/tunnel.descriptor) | tunnel | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:6f16171efa0eedf7f2b6f9e6b04cd78f019abe8b28186f90093e5aa9b3e755e5` |
| [`balance_movements/wake.descriptor`](balance_movements/wake.descriptor) | wake | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:4951856cfbd11d32d0cd7b1b41510c1b3d063e2a0940f354af4b2a7f8dc11f20` |
| [`balance_movements/withdrawal.descriptor`](balance_movements/withdrawal.descriptor) | withdrawal | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:33fefecb772a9add771612414399db869ef9cf8308b41bba53b272d26e1923fb` |
| [`classes/architecture.descriptor`](classes/architecture.descriptor) | architecture, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:c6e2db60a0d949d90d98f68516c18fa64684262732b9de8ca96735c893e58400` |
| [`classes/benchmark.descriptor`](classes/benchmark.descriptor) | benchmark, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:bd6b2c20f3f754486ea1d29752c736c39f5b03aecaea5fc32c1359b27167c412` |
| [`classes/concept.descriptor`](classes/concept.descriptor) | concept, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:22f4537da68901c215b16f6c498c1451f7c9f3185d019f744b08df02775fb008` |
| [`classes/condition.descriptor`](classes/condition.descriptor) | condition, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:c2a520a362f19318ec504ef38fc6b4ef5bb4f11b761734dcdc7722f11b6bca61` |
| [`classes/domain.descriptor`](classes/domain.descriptor) | domain, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:b768a61f9e134fe8a93bb8470be81329e8506cd4c3fa5f71b8d1a58a6e7f8615` |
| [`classes/fact.descriptor`](classes/fact.descriptor) | fact, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:b0ecdb5280e9732daa2b2333eb5ab220b050fe34a10d3a9fdbb5e05d4c164578` |
| [`classes/fault-reason.descriptor`](classes/fault-reason.descriptor) | fault-reason, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:0fec22dabc5ea93a0ac74d3fee23043a21ad885967489a8324ab868fd0e5bd4b` |
| [`classes/format.descriptor`](classes/format.descriptor) | format, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:a50cd97f5991966dfd569a796fbb7574588dd8d755a3d195f8a3a16aa217e076` |
| [`classes/layer.descriptor`](classes/layer.descriptor) | layer, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:515080d808612bb763c9ad443ad61686b7dd9979bd8d428ff4f223934b1a651a` |
| [`classes/ledger.descriptor`](classes/ledger.descriptor) | ledger, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:65e368c2126b4ed1a593a7a2ead6363b392c65c83630edceedccd90eee6c0459` |
| [`classes/lexicon.descriptor`](classes/lexicon.descriptor) | lexicon, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:8bb3ee4550ba0fe55e5f3e32e1ba3501e438120a84dcc70e3bad2de703918b3f` |
| [`classes/limit.descriptor`](classes/limit.descriptor) | limit, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:e15bd2b4641cc93baa91c6947408796eea5a0fff27bd4fea345f7fde37ed9c17` |
| [`classes/movement-kind.descriptor`](classes/movement-kind.descriptor) | movement-kind, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:abe9129c8dd256abb49fb4f7e0847f7642f0c8ff55b1e27680b808e91d0cf22c` |
| [`classes/opinion-type.descriptor`](classes/opinion-type.descriptor) | opinion-type, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:b316eb271253f1748e8fc1686a9aee1cd58be43d5353ddb54433e794893b873d` |
| [`classes/payment-protocol.descriptor`](classes/payment-protocol.descriptor) | payment-protocol, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:3a5cb39fac37ab02ff3635ad53cd682dc579dca45cf334a4050dc7aff8970ad4` |
| [`classes/promise.descriptor`](classes/promise.descriptor) | promise, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:2e4fb94ac350f2fe13c26fec62fefe6f1ac241b900e4ddb59965e3871b11c352` |
| [`classes/proof-of-work.descriptor`](classes/proof-of-work.descriptor) | proof-of-work, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:d9c9d2fbaf7ca32f72c68a8fed0d4576b0c83e9314e631cde5713e87c1bd76c1` |
| [`classes/rate.descriptor`](classes/rate.descriptor) | rate, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:c32b40f8dabbf131088c22a1ffe93685508c2676560cd089b37f0c7c50af9ffe` |
| [`classes/reputation-protocol.descriptor`](classes/reputation-protocol.descriptor) | reputation-protocol, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:b133e576054fae8a46ba24853b4770f8891f7aea48967c68652b680f067a367f` |
| [`classes/resource.descriptor`](classes/resource.descriptor) | resource, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:3a6f4a5d6815949d2b54638a62750bd51ca3b0a06e248f396ec3e2078401bf89` |
| [`classes/schema.descriptor`](classes/schema.descriptor) | schema, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:76ad94aca53dc4ec496d912ce32c87b561b68dc22475987e9c978e067a602eef` |
| [`classes/setting.descriptor`](classes/setting.descriptor) | setting, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:fb1047352fba34801b422e706be45ac26344721f23a5aac501eb816c3f6aea28` |
| [`classes/signature-scheme.descriptor`](classes/signature-scheme.descriptor) | signature-scheme, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:ef316ee2bac41936f08ce1f6742863b31ab38c535eaa6fdb6ffb74b7e14b50d8` |
| [`classes/source.descriptor`](classes/source.descriptor) | source, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:18fc29ae6ecfc8d01365b40385b3a71376544d9c20c267f9a2063458ccb62bae` |
| [`concepts/armv8.0-a.descriptor`](concepts/armv8.0-a.descriptor) | armv8.0-a, aarch64-baseline | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:73c841b1cae1289ed8dc92bf4c55cf848814e5d9fd40af5f09b15d82ada34c92` |
| [`concepts/bitcoin-proof-of-work.descriptor`](concepts/bitcoin-proof-of-work.descriptor) | bitcoin-proof-of-work, sha256d-pow | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:5b2643e31100e1d617280d2468a639b66fbbee9efeccd0cc7aee0850118ecaa3` |
| [`concepts/block-device.descriptor`](concepts/block-device.descriptor) | block-device, disk | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:5141a3ffbb7ddb45605ad8b562af57a9d0aaa322f60d3f34297e9e7178edaab3` |
| [`concepts/core.descriptor`](concepts/core.descriptor) | core, virtual cpu | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:dd4feb8c4d86787977b71f01aa0aa83af1cb0929dea63ff82a3315b671342bf3` |
| [`concepts/ergo-proof-of-work.descriptor`](concepts/ergo-proof-of-work.descriptor) | ergo-proof-of-work, autolykos2 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:b8e69a900e5a2fabfa18dfa888efa6722b412f0aa5b22a7248239c688a85b0a3` |
| [`concepts/instance.descriptor`](concepts/instance.descriptor) | instance | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:bc2007825d370c4a7920ddc4456814a1aae0ffc21de78327a6a051b0383ba2cb` |
| [`concepts/ledger.descriptor`](concepts/ledger.descriptor) | ledger | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:84a517761199424717e11244df185b527e6f1dfe2c6c035b820801f37c17e569` |
| [`concepts/linux-kernel-image-arm64.descriptor`](concepts/linux-kernel-image-arm64.descriptor) | linux-kernel-image-arm64, image | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:d59fd2804836f23c734474d681577fdd3f3487851864b2e43f51f668e683c3a9` |
| [`concepts/linux-kernel-image-x86-64.descriptor`](concepts/linux-kernel-image-x86-64.descriptor) | linux-kernel-image-x86-64, bzimage | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:f8866ff030ddf210e139d9c910f269002ed5d55cb545bb8f9ca66ce154e9bcaa` |
| [`concepts/linux-syscalls-aarch64.descriptor`](concepts/linux-syscalls-aarch64.descriptor) | linux-syscalls-aarch64 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:3cde80b4b1a14ecaa42ed5a1adf099e5b80674f64031eae462b49b2fce670f8d` |
| [`concepts/linux-syscalls-x86-64.descriptor`](concepts/linux-syscalls-x86-64.descriptor) | linux-syscalls-x86-64 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:1e9de5ae21365f42f4d5bb90711967bdd9aa2655a6792477e97bb077b1cde468` |
| [`concepts/movement.descriptor`](concepts/movement.descriptor) | movement | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:cdbda496f247bef83a823332fcc31ce82e8d99e5c00bfc81b17014601ab8395c` |
| [`concepts/node.descriptor`](concepts/node.descriptor) | node | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:ba3c6d8a958df4bb259da3a82346a321952399f056be508c89c093b261080eb2` |
| [`concepts/pci-function-id.descriptor`](concepts/pci-function-id.descriptor) | pci-function-id, pci-id | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:7f3be69df7dde75da2d4a0a70ca19082a50bf9630726642cb4a740933e1922e7` |
| [`concepts/ram.descriptor`](concepts/ram.descriptor) | ram, memory | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:fb7c3a8b6df06aced0c3448a7c053c1c5ea41e439d8d0af83af4b468fd48f757` |
| [`concepts/service.descriptor`](concepts/service.descriptor) | service | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:c04c53b64fe3b8de75cbe233b32ef2d69b722e2ae636702214ec3b3d31dc866d` |
| [`concepts/usb-device-id.descriptor`](concepts/usb-device-id.descriptor) | usb-device-id, usb-id | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:5b29ee7152898063c3196cb438cf9b2dd52db0cb50b497979e369e63d982eb31` |
| [`concepts/utc.descriptor`](concepts/utc.descriptor) | utc, coordinated universal time | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:5dede484e0108c4904d7137fd67b25e832424a69e8150399daca9b0304e39765` |
| [`concepts/utf-8.descriptor`](concepts/utf-8.descriptor) | utf-8 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:c56e4942ea159f09149ff8af30c0707c843cf289989eaf1e086f517a6697b436` |
| [`concepts/virtual-machine.descriptor`](concepts/virtual-machine.descriptor) | virtual-machine, guest | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:6ff474eb07a26b11eda537d92bddae6f1ca4e09309be63b1c881aba8550cd65c` |
| [`concepts/x86-64-v1.descriptor`](concepts/x86-64-v1.descriptor) | x86-64-v1 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:b0f1fd37dfed6238ace4bf8f053decb9de1aceaaf2fc6bd98bda28f34151fdff` |
| [`contracts/payment/bitcoin-p2wpkh.descriptor`](contracts/payment/bitcoin-p2wpkh.descriptor) | bitcoin-p2wpkh | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:202d9756740e08234a0ab305b83f5dc26026d56f7be8e4f8f0553472c6355dbc` |
| [`contracts/payment/ergo-p2pk.descriptor`](contracts/payment/ergo-p2pk.descriptor) | ergo-p2pk | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:7b0672d223c169f43d02fb0c4e74041215949bb48ef16e158fa8dca7f074b217` |
| [`contracts/reputation/ergo-reputation-proof.descriptor`](contracts/reputation/ergo-reputation-proof.descriptor) | ergo-reputation-proof, reputation proof | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:b29d5a91c8296d42ececd98c45072a10fde417e207fef56005ba44bf17f3fcc0` |
| [`dependency_sources/service-file.descriptor`](dependency_sources/service-file.descriptor) | service-file, on_filesystem | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:0d8674726c887e42387a9ef8b9e2762c6350890540458611c70c12bc32ee23dd` |
| [`documents/arm-ddi0487a-k.descriptor`](documents/arm-ddi0487a-k.descriptor) | arm-ddi0487a-k | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:d7284545bb9c597c6a880bb27ae098572b4c87f36398992874d8cf12b302db30` |
| [`documents/arm-den0022c.descriptor`](documents/arm-den0022c.descriptor) | arm-den0022c | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:810a349f26721ed7d2c46da1908c6aeb3d07ae7903b829c7232d59d495533fdd` |
| [`documents/bitcoin-core-28.1-arith_uint256.cpp.descriptor`](documents/bitcoin-core-28.1-arith_uint256.cpp.descriptor) | bitcoin-core-28.1-arith_uint256.cpp | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:fa15b7d632e7239bb0197610245baeb2005144a7af389f08bb8ba602dc4f5d17` |
| [`documents/bitcoin-core-28.1-chain.cpp.descriptor`](documents/bitcoin-core-28.1-chain.cpp.descriptor) | bitcoin-core-28.1-chain.cpp | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:b64a8e445e407d021520f0df9bbc6cb10fa798989ff81b05ac6b3e38b6bcf482` |
| [`documents/bitcoin-core-28.1-chainparams.cpp.descriptor`](documents/bitcoin-core-28.1-chainparams.cpp.descriptor) | bitcoin-core-28.1-chainparams.cpp | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:5e25182b3b1ed5fee2bc5372769d44f2a0c5c7dcde1d3fbc19c99e62062bdf76` |
| [`documents/bitcoin-core-28.1-consensus-params.h.descriptor`](documents/bitcoin-core-28.1-consensus-params.h.descriptor) | bitcoin-core-28.1-consensus-params.h | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:ed40909532ef6451e0a003f38d5123fd31a1e55a5c55933dad2ba2bcd3770189` |
| [`documents/bitcoin-core-28.1-hash.h.descriptor`](documents/bitcoin-core-28.1-hash.h.descriptor) | bitcoin-core-28.1-hash.h | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:0b7d01456517abf36911344064d4ade36e06e30ab0f1d31653f390dedf6261b1` |
| [`documents/bitcoin-core-28.1-pow.cpp.descriptor`](documents/bitcoin-core-28.1-pow.cpp.descriptor) | bitcoin-core-28.1-pow.cpp | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:e1be0083a8e645a3ee95584df0ce63562a0a383e16f4b627a24a9dd1a3164fca` |
| [`documents/bitcoin-core-28.1-primitives-block.cpp.descriptor`](documents/bitcoin-core-28.1-primitives-block.cpp.descriptor) | bitcoin-core-28.1-primitives-block.cpp | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:e381dedc920521eb31ae0a1829e927a70c28f2b858b6ed3388175108e5540346` |
| [`documents/bitcoin-core-28.1-primitives-block.h.descriptor`](documents/bitcoin-core-28.1-primitives-block.h.descriptor) | bitcoin-core-28.1-primitives-block.h | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:d84694b710854ab2a11e5745d5445c4bff1ad91f733140edf04a61ac95a7f6e5` |
| [`documents/bitcoin-core-28.1-primitives-transaction.h.descriptor`](documents/bitcoin-core-28.1-primitives-transaction.h.descriptor) | bitcoin-core-28.1-primitives-transaction.h | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:5e9cca498dacd1e86220ceae2d1a2ad0f9f91b31e9debca81bcea5934d9a566b` |
| [`documents/bitcoin-core-28.1-signet.cpp.descriptor`](documents/bitcoin-core-28.1-signet.cpp.descriptor) | bitcoin-core-28.1-signet.cpp | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:06fbb495d1f41c21e7fc776973a0bd09cac2e261be0053326c9745adff5d252e` |
| [`documents/bitcoin-core-28.1-uint256.cpp.descriptor`](documents/bitcoin-core-28.1-uint256.cpp.descriptor) | bitcoin-core-28.1-uint256.cpp | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:9af743a874f49dec9f4d5c8493ad16b7b316dcce5f317d5ac16a7086230feaaf` |
| [`documents/busybox-1.37.0-linux-amd64.descriptor`](documents/busybox-1.37.0-linux-amd64.descriptor) | busybox-1.37.0-linux-amd64 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:c5c5c21d8ae39b3fdaebd250b12fe60240db381d94721e108efd8e7039967438` |
| [`documents/busybox-1.37.0-linux-arm64.descriptor`](documents/busybox-1.37.0-linux-arm64.descriptor) | busybox-1.37.0-linux-arm64 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:322e9b77b924299be63b175495f7372cdc61531de62d8cd4969067dc9cd89dbc` |
| [`documents/busybox-1.37.0-source.descriptor`](documents/busybox-1.37.0-source.descriptor) | busybox-1.37.0-source | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:02f905e0ef7398ecc786a74043d97ba83303fadb8f804eedeae727aec33e9fcf` |
| [`documents/bzip2-1.0.8-manual.descriptor`](documents/bzip2-1.0.8-manual.descriptor) | bzip2-1.0.8-manual | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:e64c20e3cb66050811dfcc4ed96a2b14b41fcb3821a1ae70abe09578ae3f9bd3` |
| [`documents/celaut-proto-amount.descriptor`](documents/celaut-proto-amount.descriptor) | celaut-proto-amount, celaut.Amount | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:f5142de01a4ac56fd0301bece53bb2bce63d391dc76e6f9206395d4e5d9620a9` |
| [`documents/celaut-proto-architecture-resources.descriptor`](documents/celaut-proto-architecture-resources.descriptor) | celaut-proto-architecture-resources, celaut.ArchitectureResources | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:843edf67c2e5b7a795956ababc89e57d8109cb53cf97699cca521f9fdad2ba44` |
| [`documents/celaut-proto-balance-movement.descriptor`](documents/celaut-proto-balance-movement.descriptor) | celaut-proto-balance-movement, celaut.BalanceMovement | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:00576ae72f327026ab2dcd1a4abbbbe7d0cf31ce59020c9ee225632ec8337c47` |
| [`documents/celaut-proto-balance-statement.descriptor`](documents/celaut-proto-balance-statement.descriptor) | celaut-proto-balance-statement, celaut.BalanceStatement | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:baf58b3ab5e7a97b04d188a10cb299f4a001f4751048cf330792a110e7e83338` |
| [`documents/celaut-proto-bytes-key-value.descriptor`](documents/celaut-proto-bytes-key-value.descriptor) | celaut-proto-bytes-key-value, celaut.BytesKeyValue | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:5200890f0a6919df6efa4e28f3e0e39e36c7bd184a9cfd1ecf2f047337c46691` |
| [`documents/celaut-proto-client.descriptor`](documents/celaut-proto-client.descriptor) | celaut-proto-client, celaut.Client | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:a1c27111e50ffb103d1456eeea5b341747b0662cdc76d2c648453ef33a75a1d0` |
| [`documents/celaut-proto-contract-rate.descriptor`](documents/celaut-proto-contract-rate.descriptor) | celaut-proto-contract-rate, celaut.ContractRate | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:2551be4e447c88cffc328cb6f8fd241776e740bbfc5827e2f79ec90c974fd8a2` |
| [`documents/celaut-proto-contract.descriptor`](documents/celaut-proto-contract.descriptor) | celaut-proto-contract, celaut.Contract | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:0c9ccbd3f1d3b476ca4db2c4d10f7d8917e2b298728fb5b751f4e588954f82d0` |
| [`documents/celaut-proto-descriptor-key-value.descriptor`](documents/celaut-proto-descriptor-key-value.descriptor) | celaut-proto-descriptor-key-value, celaut.DescriptorKeyValue | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:34d01a711048fe6c53470ce83aa07c52b90b522d48b542bd4c2cde7e8b7ec18a` |
| [`documents/celaut-proto-descriptor.descriptor`](documents/celaut-proto-descriptor.descriptor) | celaut-proto-descriptor, celaut.Descriptor | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:13a014cd8e66b6a6428d37b6339ab3478b710082cf547ec6d8674354443717a8` |
| [`documents/celaut-proto-device.descriptor`](documents/celaut-proto-device.descriptor) | celaut-proto-device, celaut.Device | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:73e809a9a50e3e05cac28e195b8909a22848bec0e77c6ff3ff13382632597512` |
| [`documents/celaut-proto-estimated-cost.descriptor`](documents/celaut-proto-estimated-cost.descriptor) | celaut-proto-estimated-cost, celaut.EstimatedCost | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:c724de0d60f014eafd733b3937c7c9fbab132e9d7588c0c83793a2f63508a97d` |
| [`documents/celaut-proto-event-chain.descriptor`](documents/celaut-proto-event-chain.descriptor) | celaut-proto-event-chain, celaut.EventChain | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:26ded0fc1649199ab58b05608631a34b62330e76518e1ca100dd25911f525a16` |
| [`documents/celaut-proto-formal-part.descriptor`](documents/celaut-proto-formal-part.descriptor) | celaut-proto-formal-part, celaut.FormalPart | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:ec5bf0337cd72df82384e843d6dc7b922c21e680a13afd4af8de26e64be7626d` |
| [`documents/celaut-proto-hash.descriptor`](documents/celaut-proto-hash.descriptor) | celaut-proto-hash, celaut.Hash | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:06756db60bd125d669402f2f650e5238475b1394383174923b2c6350a5c669af` |
| [`documents/celaut-proto-layer.descriptor`](documents/celaut-proto-layer.descriptor) | celaut-proto-layer, celaut.Layer | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:b4a3663fb1936b591f83334538607273cb5d77a3eca425a14cde764f5d710f72` |
| [`documents/celaut-proto-limit.descriptor`](documents/celaut-proto-limit.descriptor) | celaut-proto-limit, celaut.Limit | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:4aca4fa7d9fb7c28b6ad9bdaa337185c42682174a2cc2779c6b81d9870abf795` |
| [`documents/celaut-proto-peer.descriptor`](documents/celaut-proto-peer.descriptor) | celaut-proto-peer, celaut.Peer | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:8d12191f410b985b9f993693527d142e631e43575882df0c22bc23f8620d339a` |
| [`documents/celaut-proto-policy.descriptor`](documents/celaut-proto-policy.descriptor) | celaut-proto-policy, celaut.Policy | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:bd366faf17bb497d23ab54e669b2f3e460ba33cc688f40c907c5d8baea16b060` |
| [`documents/celaut-proto-quantity.descriptor`](documents/celaut-proto-quantity.descriptor) | celaut-proto-quantity, celaut.Quantity | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:1934a4bd5ee6149730ac9af330906627932ac866782231500c384c234d61cc2d` |
| [`documents/celaut-proto-rate.descriptor`](documents/celaut-proto-rate.descriptor) | celaut-proto-rate, celaut.Rate | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:abf9aa4bc25d577ed72dab1c31ec3133f6ebfaca38e1c547a548e46957fa253b` |
| [`documents/celaut-proto-reputation-opinion.descriptor`](documents/celaut-proto-reputation-opinion.descriptor) | celaut-proto-reputation-opinion, celaut.ReputationOpinion | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:2db4a27dcb1927e8dbce70b1307ca56cc33e5cac3c042bfd15394dc78bb07214` |
| [`documents/celaut-proto-reputation-proof.descriptor`](documents/celaut-proto-reputation-proof.descriptor) | celaut-proto-reputation-proof, celaut.ReputationProof | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:ed881d608e981748210ead4829903e50900965378183b69e7bcbd91958eca3ff` |
| [`documents/celaut-proto-service-api-slot.descriptor`](documents/celaut-proto-service-api-slot.descriptor) | celaut-proto-service-api-slot, celaut.Service.Api.Slot | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:8b3a52aa645505aacba2b4132abdbb575f15fc501d3a15f67a4039f4720b4b92` |
| [`documents/celaut-proto-service-api.descriptor`](documents/celaut-proto-service-api.descriptor) | celaut-proto-service-api, celaut.Service.Api | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:2ed31328756d8704f2529b0862b7fb3237a9bd5d61b1b885662014efbdd8055e` |
| [`documents/celaut-proto-service-container-init.descriptor`](documents/celaut-proto-service-container-init.descriptor) | celaut-proto-service-container-init, celaut.Service.Container.Init | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:affdef63e71783e7f6b240f8b6ac53f92af0be4ca268c2cd30c8604573c6d808` |
| [`documents/celaut-proto-service-container-resources.descriptor`](documents/celaut-proto-service-container-resources.descriptor) | celaut-proto-service-container-resources, celaut.Service.Container.Resources | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:0d88edb28068f5b80be05529d98f5f5811c54f8fa58a34848243215a2181db4a` |
| [`documents/celaut-proto-service-container.descriptor`](documents/celaut-proto-service-container.descriptor) | celaut-proto-service-container, celaut.Service.Container | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:3de04d32190c3bbe9a08a71ddfeb2db57e3753f2eed577b9b3d964505328dc6f` |
| [`documents/celaut-proto-service-network.descriptor`](documents/celaut-proto-service-network.descriptor) | celaut-proto-service-network, celaut.Service.Network | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:508fe4bec292ffc8c7b8ca7d0834788a38e742b22130d7a7c1c3282b8c12eaf6` |
| [`documents/celaut-proto-service.descriptor`](documents/celaut-proto-service.descriptor) | celaut-proto-service, celaut.Service | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:f090d9e048e4a8f87950b4b576fd2d28d0dc487e4f240f43e3caff7ac7131e16` |
| [`documents/celaut-proto-signed.descriptor`](documents/celaut-proto-signed.descriptor) | celaut-proto-signed, celaut.Signed | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:ffac5e956ca4c5e547a7d1ea4efcd6da654fb56a30b716de997dd9a2f0355b2c` |
| [`documents/celaut-proto-start-receipt.descriptor`](documents/celaut-proto-start-receipt.descriptor) | celaut-proto-start-receipt, celaut.StartReceipt | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:ba36ce389122c37ee6f6900ac374505b5c65032e1ff1024ab41330e6faa7fe44` |
| [`documents/celaut-proto-tunnel-checkpoint.descriptor`](documents/celaut-proto-tunnel-checkpoint.descriptor) | celaut-proto-tunnel-checkpoint, celaut.TunnelCheckpoint | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:02e4160cf16f954d02a864c3bf1ed5bb0e5bc32644b54077b636e75125b600b0` |
| [`documents/celaut-proto-uri.descriptor`](documents/celaut-proto-uri.descriptor) | celaut-proto-uri, celaut.Uri | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:0d229dbd598cca24f92e1dd7eee3164955078f636901d11da0fec5584c9ea97a` |
| [`documents/chat-proto-chat-chat-entry.descriptor`](documents/chat-proto-chat-chat-entry.descriptor) | chat-proto-chat-chat-entry, celaut.chat.ChatEntry | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:9f602b3a037cac3330834d868aa1e1198d38d08dd15cd3b2aa85c77ca4170d40` |
| [`documents/commonmark-0.31.2.descriptor`](documents/commonmark-0.31.2.descriptor) | commonmark-0.31.2 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:24c84c6be3159ec881d9ee0ff6f0df22423dc40ebff5b7b8e6a1ee00e8de18d1` |
| [`documents/devicetree-specification-v0.4.descriptor`](documents/devicetree-specification-v0.4.descriptor) | devicetree-specification-v0.4 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:aa35529525658b42d19ea1e68db4d9e24d0bb6c619b3e53b72a4e3314a8a074d` |
| [`documents/dt-schema-v2026.09-chosen.descriptor`](documents/dt-schema-v2026.09-chosen.descriptor) | dt-schema-v2026.09-chosen | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:f2c65e2b7abed4f02e2d270c75978637bf14ee19b57ac3c5328103e43625d224` |
| [`documents/dt-schema-v2026.09-types.descriptor`](documents/dt-schema-v2026.09-types.descriptor) | dt-schema-v2026.09-types | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:6f520f7e4a486964d391e84370c27ee12ec2f6ed8f7f73e2ff29767a1211f171` |
| [`documents/ergo-6.0.8-application-conf.descriptor`](documents/ergo-6.0.8-application-conf.descriptor) | ergo-6.0.8-application-conf | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:643c5b08de04f748bf4b5bf49f211b7141c8f6912d6b77d8e03a4e7bf26512e8` |
| [`documents/ergo-6.0.8-autolykos-pow-scheme.descriptor`](documents/ergo-6.0.8-autolykos-pow-scheme.descriptor) | ergo-6.0.8-autolykos-pow-scheme | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:115ed93983d73cb4ffc91629abdd4d9dfa43eb67c5466652a717b534f574b5d6` |
| [`documents/ergo-6.0.8-autolykos-solution.descriptor`](documents/ergo-6.0.8-autolykos-solution.descriptor) | ergo-6.0.8-autolykos-solution | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:6180be8376783e9a462bf22b31fda4d0256012035fa0670f95f3d4484d462480` |
| [`documents/ergo-6.0.8-constants.descriptor`](documents/ergo-6.0.8-constants.descriptor) | ergo-6.0.8-constants | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:530a5e8913496fd6ffbe371879c93da72e917ba46090c35d6b7de6dc3027bf30` |
| [`documents/ergo-6.0.8-difficulty-adjustment.descriptor`](documents/ergo-6.0.8-difficulty-adjustment.descriptor) | ergo-6.0.8-difficulty-adjustment | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:96b0c5044e01a49950cece7fc6959aad3114c7fb9c440573a1bb5a69d5a921fc` |
| [`documents/ergo-6.0.8-difficulty-serializer.descriptor`](documents/ergo-6.0.8-difficulty-serializer.descriptor) | ergo-6.0.8-difficulty-serializer | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:c62b4743e49a57d58632a131e5d08306eab9fb96497f98e45695fb22933377d2` |
| [`documents/ergo-6.0.8-header-serializer.descriptor`](documents/ergo-6.0.8-header-serializer.descriptor) | ergo-6.0.8-header-serializer | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:76b4df26546c9fe7a6517344d6bdf3f12241a57c8a343e02e7699115451e082b` |
| [`documents/ergo-6.0.8-header.descriptor`](documents/ergo-6.0.8-header.descriptor) | ergo-6.0.8-header | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:7cd236df0b3e037ef73f44dc8892f722f14cdabd14b5389c038fe420afcd0667` |
| [`documents/ergo-6.0.8-headers-processor.descriptor`](documents/ergo-6.0.8-headers-processor.descriptor) | ergo-6.0.8-headers-processor | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:107120ea8397934ed4da6502d454098983c668b3416ef11173f34176a3c4fd5d` |
| [`documents/ergo-6.0.8-mainnet-conf.descriptor`](documents/ergo-6.0.8-mainnet-conf.descriptor) | ergo-6.0.8-mainnet-conf | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:fe118240c77fc31b6c46c5dfab640d32bf4ca096fe22268ba2fb45e30de2ac85` |
| [`documents/ergo-6.0.8-openapi.descriptor`](documents/ergo-6.0.8-openapi.descriptor) | ergo-6.0.8-openapi | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:567ee8fd554410491ef01a9a865248db9392cf11df55c7416d7f1865a0aba3ff` |
| [`documents/ergo-eip-37.descriptor`](documents/ergo-eip-37.descriptor) | ergo-eip-37 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:35995965f5965698587f65519533fd25b3c93f4a9de25e7ba1784ae53dce3c70` |
| [`documents/ergo-eip-4.descriptor`](documents/ergo-eip-4.descriptor) | ergo-eip-4 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:45ff37f27615c2dec84d0abb65451c037dae8fe7365faf3eee5023feb058a452` |
| [`documents/grpc-protocol-http2.descriptor`](documents/grpc-protocol-http2.descriptor) | grpc-protocol-http2 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:f0ec6b67d872ce5f1b3f7b7d7b43ea320c46e4d40d43a5299106858d3926dfbd` |
| [`documents/grpc-status-codes.descriptor`](documents/grpc-status-codes.descriptor) | grpc-status-codes | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:b17c95f8f4e6b23aa070eecc4519f9410877bdd96b9169edbb007d80404a8230` |
| [`documents/html-4.01.descriptor`](documents/html-4.01.descriptor) | html-4.01 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:d162eb129bce231795322a5acc52e01edd84545ca1a480b9d2a39fd55bfce3bb` |
| [`documents/html-5.2.descriptor`](documents/html-5.2.descriptor) | html-5.2 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:2b063f7c1c023a66633f95b24e14170543b4ac6ecaaf7d9efe940a9e012096b4` |
| [`documents/intel-sdm-325462-093.descriptor`](documents/intel-sdm-325462-093.descriptor) | intel-sdm-325462-093 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:68d06f57426e4b094e5e9e396336535cb8176e3027f3795e4f6b3e84963f015c` |
| [`documents/iso-c99-n1256.descriptor`](documents/iso-c99-n1256.descriptor) | iso-c99-n1256 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:015f5c91e30adec034d27776c94b7941bef3e48a13b7608fcbb87910d08a935f` |
| [`documents/itu-r-tf-460-6.descriptor`](documents/itu-r-tf-460-6.descriptor) | itu-r-tf-460-6 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:6d0bd7c2ec5707261729c107f3261edcafdce56049c576b4d7f5770619d2ee7a` |
| [`documents/linux-6.12-arm64-booting.descriptor`](documents/linux-6.12-arm64-booting.descriptor) | linux-6.12-arm64-booting | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:c3e9cb27c7a2f96dd4f2122e297b3f5f3d6a647eb8ff5a93571cfa9b0abca7fb` |
| [`documents/linux-6.12-arm64-elf-hwcaps.descriptor`](documents/linux-6.12-arm64-elf-hwcaps.descriptor) | linux-6.12-arm64-elf-hwcaps | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:5e9d715ca03b1fd5a2273afe66edd2d5e0014c1e3646243ee329fcb6b8ce22d8` |
| [`documents/linux-6.12-arm64-syscall-abis.descriptor`](documents/linux-6.12-arm64-syscall-abis.descriptor) | linux-6.12-arm64-syscall-abis | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:e024823d3d94d89e9aba6f569b35e8b5ce26c14ac790002b0071a74a8d8c9a18` |
| [`documents/linux-6.12-devices.descriptor`](documents/linux-6.12-devices.descriptor) | linux-6.12-devices | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:e3727d56eafeff53636fa37d9e04a1988e47bd31b75753d657b08386375dfb31` |
| [`documents/linux-6.12-initramfs-buffer-format.descriptor`](documents/linux-6.12-initramfs-buffer-format.descriptor) | linux-6.12-initramfs-buffer-format | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:c54f475a16f8f3d07377ef2f8722c19c56f0b2cbc4f02f94fd18dbe4eaf3d940` |
| [`documents/linux-6.12-pci-ecam.descriptor`](documents/linux-6.12-pci-ecam.descriptor) | linux-6.12-pci-ecam | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:c4ab5d9fc33b40e1d7cfb3522fbe4e8b0eeedb13dd1409ccd4b54be327b21e6a` |
| [`documents/linux-6.12-pci-regs.descriptor`](documents/linux-6.12-pci-regs.descriptor) | linux-6.12-pci-regs | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:b57151313eb3ec18836b20c526ee753616a9546412dbaa4a494bfd04fe75e4fa` |
| [`documents/linux-6.12-psci-binding.descriptor`](documents/linux-6.12-psci-binding.descriptor) | linux-6.12-psci-binding | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:e8a09e823c92a22ac4e96038b007a6bca411f5249d4058d03539f06d502db31a` |
| [`documents/linux-6.12-syscall-64-table.descriptor`](documents/linux-6.12-syscall-64-table.descriptor) | linux-6.12-syscall-64-table | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:54eb16ccfd39af17c03e9a165aa1f47a63ec368a0168faf83b4880e91aa33ab3` |
| [`documents/linux-6.12-syscall-table.descriptor`](documents/linux-6.12-syscall-table.descriptor) | linux-6.12-syscall-table | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:18c174d0ab36a800ff6e8dd6c93420f8d38a7bbccac840c96f98f412b3f53c2b` |
| [`documents/linux-6.12-x86-boot-protocol.descriptor`](documents/linux-6.12-x86-boot-protocol.descriptor) | linux-6.12-x86-boot-protocol | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:2476cd968bae1308180f27174e90ac8a9f67e4ed3d61e6a2b94f9f780f277f32` |
| [`documents/linux-6.12-x86-zero-page.descriptor`](documents/linux-6.12-x86-zero-page.descriptor) | linux-6.12-x86-zero-page | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:2e0488b482cf9e1328c1330a990fb953e01669a3ffed3cc3e58b445b33a64376` |
| [`documents/man-pages-6.10.descriptor`](documents/man-pages-6.10.descriptor) | man-pages-6.10 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:9e84e6e92ef4a2467f2ce5f29764a68a2eac8d95293cb646496ec7b72fbcd7f5` |
| [`documents/observe-proto-observe-observe-checkpoint.descriptor`](documents/observe-proto-observe-observe-checkpoint.descriptor) | observe-proto-observe-observe-checkpoint, celaut.observe.ObserveCheckpoint | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:48e2165b2f28e14d9d8827c80f12c1a79d4f7cb3a9a877910cc5370099accf3e` |
| [`documents/openapi-3.0.2.descriptor`](documents/openapi-3.0.2.descriptor) | openapi-3.0.2 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:763456c2b5fb6a9d1e7f86f03f94e7d2d8e1939ddb48e992923c9f648a9bd5ec` |
| [`documents/pdf-32000-1-2008.descriptor`](documents/pdf-32000-1-2008.descriptor) | pdf-32000-1-2008 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:17ed0cd11710478836ba97de87dc2e5a2a37e40c5e1bab734254483ade43ea35` |
| [`documents/posix-2024-base-definitions-chapter-3.descriptor`](documents/posix-2024-base-definitions-chapter-3.descriptor) | posix-2024-base-definitions-chapter-3 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:406361dd5c88e7a71d86ffdb95219defd3cea8323dca0893d303129296669401` |
| [`documents/posix-2024-pax.descriptor`](documents/posix-2024-pax.descriptor) | posix-2024-pax | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:a5f7ec19d1b00a90ef42a5d45da7ba9554cf4cb2afb67609b570af69db4ae721` |
| [`documents/protobuf-dev-encoding-7712b0c3.descriptor`](documents/protobuf-dev-encoding-7712b0c3.descriptor) | protobuf-dev-encoding-7712b0c3 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:bcf49ee8f2b2ef864f737a992b1c6095f60714c8bbce381bcee75bbe423fc137` |
| [`documents/protobuf-dev-proto3-spec-7712b0c3.descriptor`](documents/protobuf-dev-proto3-spec-7712b0c3.descriptor) | protobuf-dev-proto3-spec-7712b0c3 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:f7e6c2b8d7789cc7620a6036cab3c47d8a50ac799807152556a3d7fed909d4f0` |
| [`documents/restructuredtext-0.21.2.descriptor`](documents/restructuredtext-0.21.2.descriptor) | restructuredtext-0.21.2 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:fcd9e9917fb4b0a0f88deffeb7eefbf825068d5d5457cae4bbf3df8fea7ccdbd` |
| [`documents/rfc-1034.descriptor`](documents/rfc-1034.descriptor) | rfc-1034 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:5c32e251af7df512c0fc4e0162db5ae104be91b1463dd3669c876c3c0e34bbb2` |
| [`documents/rfc-1035.descriptor`](documents/rfc-1035.descriptor) | rfc-1035 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:91c95e33dbcda38993c553f125465b5fa4050229bc1a07aae87abf0aa6625255` |
| [`documents/rfc-20.descriptor`](documents/rfc-20.descriptor) | rfc-20 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:b96c9ff55691b1300e9342844a49e4e4999a070b87eca5a6e748d3f40a1eb1e6` |
| [`documents/rfc-2045.descriptor`](documents/rfc-2045.descriptor) | rfc-2045 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:69d54574ccf9d3fb517acbbfcd4adb1a84f352d5b81d03efa3776e735c70fc82` |
| [`documents/rfc-3629.descriptor`](documents/rfc-3629.descriptor) | rfc-3629 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:d64aba479d722fcfc33c3fafd0b02988e901ddbfbcc567b793a83e7fd7a1e5d8` |
| [`documents/rfc-3986.descriptor`](documents/rfc-3986.descriptor) | rfc-3986 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:11104531206fdf792f572cd86137da91e20fe9b89a8b1e9f8bef44804d78814d` |
| [`documents/rfc-5234.descriptor`](documents/rfc-5234.descriptor) | rfc-5234 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:fa6a37c6cfb7d5f04c244485d92529eb34e0013b00a6fe74db9510a5e93c39d9` |
| [`documents/rfc-5322.descriptor`](documents/rfc-5322.descriptor) | rfc-5322 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:ba6b3299142c501cac6041f47fb14b52f98bef00f39aa322951a9fc5965f9b84` |
| [`documents/rfc-7405.descriptor`](documents/rfc-7405.descriptor) | rfc-7405 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:56aff31c14d342d24a921494d30fa684966a7fd70dedadea2ff23e537cfcfc40` |
| [`documents/rfc-768.descriptor`](documents/rfc-768.descriptor) | rfc-768 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:9c3dac3053f37294c9101baca87365c4bf3c8a6283876c3879e6c30b63c605bf` |
| [`documents/rfc-791.descriptor`](documents/rfc-791.descriptor) | rfc-791 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:6d535d150c3b24a5146d2021c7c2c82fa6fd88379ff638f2cd24d6a67d87c1d9` |
| [`documents/rfc-8259.descriptor`](documents/rfc-8259.descriptor) | rfc-8259 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:3f71a67fd572932a0f52318806c0c457b25a467764047f5477b2b8df64be7dea` |
| [`documents/rfc-8785.descriptor`](documents/rfc-8785.descriptor) | rfc-8785 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:53a4aea1cb1746725d843b45eaa5edb042a936555ed1cd5a5e54c9794fcb67f8` |
| [`documents/rfc-9110.descriptor`](documents/rfc-9110.descriptor) | rfc-9110 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:63ceafe600c05befed88e7f9d7e8a945c4eb765375a3477b78b96d5f512096ab` |
| [`documents/rfc-9112.descriptor`](documents/rfc-9112.descriptor) | rfc-9112 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:9225829df2e5ff1ce7b4b64317d24a986361613d278fecc802e1e34077caca62` |
| [`documents/rfc-9113.descriptor`](documents/rfc-9113.descriptor) | rfc-9113 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:0b78686337b3dae51aa878931f295d60c03bbbc4466d8cbdce0cdf56cdb73ded` |
| [`documents/rfc-9293.descriptor`](documents/rfc-9293.descriptor) | rfc-9293 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:e7394ed1fc2a40524b76118935c0cd14d5e48c90ae7a6dde0e2ef5fd1332927b` |
| [`documents/sec1-v2.descriptor`](documents/sec1-v2.descriptor) | sec1-v2 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:68d300e7c580572328448d1640dd07cc22b500da9a6ad1d3abea1174598b6c96` |
| [`documents/sigma-6.0.7-colls.descriptor`](documents/sigma-6.0.7-colls.descriptor) | sigma-6.0.7-colls | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:58cc44a1cf4646e1eaf9d6673b35d4fcb16b84f48ef59d044cd30daad11f36b7` |
| [`documents/sigma-6.0.7-ergobox.descriptor`](documents/sigma-6.0.7-ergobox.descriptor) | sigma-6.0.7-ergobox | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:f564ee84d8ce681f4cb1fd3472f2334f5178c29ed5e68fcb610e7f9a07b9594a` |
| [`documents/sigma-6.0.7-ergotree.descriptor`](documents/sigma-6.0.7-ergotree.descriptor) | sigma-6.0.7-ergotree | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:cdba1393ba02c92f1ef0bd5858e6f7b6a02b32bfbf6291f8cfd01f6aa9c55b6d` |
| [`documents/stone.descriptor`](documents/stone.descriptor) | stone | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:48d32b7890f788cf6043451c2bdc3d03a323e1ebc3174d7263ad30fbdc82dfcf` |
| [`documents/tis-elf-1.2.descriptor`](documents/tis-elf-1.2.descriptor) | tis-elf-1.2 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:9d7392ad82371d4ad3a243d5b1b0649081677f2c21af0bc6f8537e12373c55e4` |
| [`documents/unicode-18.0.0-unicodedata.descriptor`](documents/unicode-18.0.0-unicodedata.descriptor) | unicode-18.0.0-unicodedata | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:888420a8c91946c0a81f0fabc2071617a15b1d3d5317c96849c68a6d94d1fda2` |
| [`documents/usb-2.0-specification.descriptor`](documents/usb-2.0-specification.descriptor) | usb-2.0-specification | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:b20fc088ebc9c82c127bcf76fd51b922b89ec022a05add87f67be09b2a096679` |
| [`documents/virtio-1.3.descriptor`](documents/virtio-1.3.descriptor) | virtio-1.3 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:9f7141ab44f00c9e3efc2a920e565ed589b0a7015b6aad5a5c446345696ed808` |
| [`documents/wg21-n4861.descriptor`](documents/wg21-n4861.descriptor) | wg21-n4861 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:545bbb3d89f68a77eed1aca2e71330a990a22418c8569ad3f00c02eaeddb1825` |
| [`documents/yaml-1.2.2.descriptor`](documents/yaml-1.2.2.descriptor) | yaml-1.2.2 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:19dcfae80992d7de03b3c1efa8180aa127d1f012ef5f6311ec5005045d53622f` |
| [`environment_formats/any.descriptor`](environment_formats/any.descriptor) | any, text | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:f1767a20842191a0dd49f6b8b762dfcf3d254b6205ee67307377d1c22ab97fb9` |
| [`facts/architecture_resources/device-id.descriptor`](facts/architecture_resources/device-id.descriptor) | device-id | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:8ef0b7cdf00a4b20dd11359f845d34b1617758baf59156ea66c65167e386b361` |
| [`facts/architecture_resources/device-links.descriptor`](facts/architecture_resources/device-links.descriptor) | device-links, nvlink | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:e19ffe6e77c7130041f165096f7e5423a09763bf7c029df2fcea3345e66b55e0` |
| [`facts/architecture_resources/device-place.descriptor`](facts/architecture_resources/device-place.descriptor) | device-place, location | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:9920bfa77f6d5b099b92b895668f94f9e18017a562b551eca3ef07ba3eccfc69` |
| [`facts/architecture_resources/pci-model.descriptor`](facts/architecture_resources/pci-model.descriptor) | pci-model, pci | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:14409f730c7661f4e9d81fa0777cc78c4ff0c72c9f423de4083273af83731739` |
| [`facts/architecture_resources/usb-model.descriptor`](facts/architecture_resources/usb-model.descriptor) | usb-model, usb | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:974c6ad23341fab755ef3a30376071986485e92b8fb456cbae87dc55502c415b` |
| [`facts/start_receipt/device-models.descriptor`](facts/start_receipt/device-models.descriptor) | device-models | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:f2bc1ac0227380f11a91e9254e3e6b69b43c0c68383a40d88d8d94577c3a840b` |
| [`facts/start_receipt/guest-kernel.descriptor`](facts/start_receipt/guest-kernel.descriptor) | guest-kernel, kernel | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:855ce116e149659d4b05b644c9006b244523854de33955a9200a5c9ee33fdbf4` |
| [`facts/uri/address-expiry.descriptor`](facts/uri/address-expiry.descriptor) | address-expiry, expiry | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:c4dc2187f5800f67f94e5735a04586227b11096b9e72f7cfb7aeac9442358143` |
| [`fault_reasons/instance-hibernated-unannounced.descriptor`](fault_reasons/instance-hibernated-unannounced.descriptor) | instance-hibernated-unannounced, instance_hibernated_unannounced | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:7502f42b322df5146d6cdf9ce7d8709983c78cb25db92957d25dd0a41c158a18` |
| [`fault_reasons/instance-stopped-unannounced.descriptor`](fault_reasons/instance-stopped-unannounced.descriptor) | instance-stopped-unannounced, instance_stopped_unannounced | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:4bdf65bdfcd18155507b9914c86ab15e788edbccc0c0194bef00f73689c80f32` |
| [`fault_reasons/killed-with-mu.descriptor`](fault_reasons/killed-with-mu.descriptor) | killed-with-mu, killed_with_mu | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:745927156238329155b43556a74921455496874088f9be24ec29f656b5661760` |
| [`fault_reasons/maintenance-overcharged.descriptor`](fault_reasons/maintenance-overcharged.descriptor) | maintenance-overcharged, maintenance_overcharged | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:9f8d8df1b3c8582494fc347f9490c0892d51cb4c4afc1d34dd2590b43579f5f0` |
| [`fault_reasons/maintenance-while-unreachable.descriptor`](fault_reasons/maintenance-while-unreachable.descriptor) | maintenance-while-unreachable, maintenance_while_unreachable | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:505541408beac386e503ffaa7f6002771106185ad52b98dc647085a30bfd0812` |
| [`fault_reasons/statement-contradicts-receipt.descriptor`](fault_reasons/statement-contradicts-receipt.descriptor) | statement-contradicts-receipt, statement_contradicts_receipt | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:f5641fa8d2b16fba29f2209f8df5e38840e3ee4254ab51e6c0a118a098a7058d` |
| [`fault_reasons/statement-inconsistent.descriptor`](fault_reasons/statement-inconsistent.descriptor) | statement-inconsistent, statement_inconsistent | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:61a8a32dea2c4498f63fd3bd405b5112a869e9cd592f654e555f9fd8f5365f25` |
| [`fault_reasons/statement-overcharged.descriptor`](fault_reasons/statement-overcharged.descriptor) | statement-overcharged, statement_overcharged | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:0258494f847d7e067694a36f7445e688e61dbdf04fa43ccc8c07c5b95a8df8ed` |
| [`ledgers/bitcoin-mainnet.descriptor`](ledgers/bitcoin-mainnet.descriptor) | bitcoin-mainnet | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:896e2e171266db9a52886d746ca4cf55099244376171b18703e841313ef255d9` |
| [`ledgers/bitcoin-regtest.descriptor`](ledgers/bitcoin-regtest.descriptor) | bitcoin-regtest | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:560610a0ee750d69d08929f2b6b1081654f71217c98a3fc001094f3b7d9c3895` |
| [`ledgers/bitcoin-signet.descriptor`](ledgers/bitcoin-signet.descriptor) | bitcoin-signet | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:a5fd93481f6bd610519fd3d8dad482e0b779b22fa44e89371710857c315e8148` |
| [`ledgers/bitcoin-testnet.descriptor`](ledgers/bitcoin-testnet.descriptor) | bitcoin-testnet | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:d1d56377d6e645705a2663c5ce38d13a6eecde678dc7cd4e668b2ecc9cbd1d24` |
| [`ledgers/ergo-mainnet.descriptor`](ledgers/ergo-mainnet.descriptor) | ergo-mainnet | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:3e3818c1e8408bb2d93a4126bbe12043dc28babfc5da6c7997a383e40d2e9c6d` |
| [`lexicons/bitcoin-core.descriptor`](lexicons/bitcoin-core.descriptor) | lexicon, bitcoin | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:89fa847517c5d9142759b9cc20376ed03403568a4c9f7541fb0c04f8ce66832b` |
| [`lexicons/celaut-core.descriptor`](lexicons/celaut-core.descriptor) | lexicon, celaut | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:a797b55273084bdb4a669e5c90e8668d511d197509d1daf46fc6773ddf630061` |
| [`lexicons/cpu-architecture.descriptor`](lexicons/cpu-architecture.descriptor) | lexicon, cpu | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:31ada6d620ab2e9ab12a830a75b980380a76c3eb19ebf45612f5ef7341f0f85f` |
| [`lexicons/cryptography.descriptor`](lexicons/cryptography.descriptor) | lexicon, cryptography | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:933b81ece1d01268b0cd19d178db196e59ce6c23d69423ec49d8a02f1de3d5e6` |
| [`lexicons/ergo-sigma.descriptor`](lexicons/ergo-sigma.descriptor) | lexicon, ergo, sigma | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:08a0f7079d0b22a81848dbe06bf3d7d8160e8813c5c518b033c3044e24ed3dcb` |
| [`lexicons/ledger-terms.descriptor`](lexicons/ledger-terms.descriptor) | lexicon, ledger | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:12659af33c5531006fb08a1de868d68c772a49f2d0dcfc29303ca2e2f917fb53` |
| [`lexicons/linux-abi.descriptor`](lexicons/linux-abi.descriptor) | lexicon, linux, busybox | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:cbb4cb51085bf3500c377a449e48a0b9e419f102e1b088120ee672a04e5e891c` |
| [`lexicons/protobuf-encoding.descriptor`](lexicons/protobuf-encoding.descriptor) | lexicon, protobuf | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:247890a187da1905abb97f7947a3508281bf87827c8956f5c5b289714266e6a6` |
| [`lexicons/rpc-serialization.descriptor`](lexicons/rpc-serialization.descriptor) | lexicon, rpc, protobuf | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:8871cb57802e687a4dc8064e49351a8f877fbb6a11488469027004870dec67e6` |
| [`lexicons/technical-english-core.descriptor`](lexicons/technical-english-core.descriptor) | lexicon | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:a1635c6ebc07256953242f8b2efaa0c8c31406d07a39ffe8a1378d14a7ac0dbb` |
| [`lexicons/text-notation.descriptor`](lexicons/text-notation.descriptor) | lexicon, notation | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:3aa0840b3dd161c71139d595d43f95dffd066c9ce7fdba71a14ce09e613b1205` |
| [`lexicons/web-formats.descriptor`](lexicons/web-formats.descriptor) | lexicon, web | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:08393c0e8d7c5922a53cb291a4e4dbee98ccc11fe38fded555ae75810c2f06c1` |
| [`limits/calls.descriptor`](limits/calls.descriptor) | calls, rate limit | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:5964678fc4a29a56b6336497670b48ad667169886aac77deabadcfa43eb01a91` |
| [`limits/chat-message-bytes.descriptor`](limits/chat-message-bytes.descriptor) | chat-message-bytes | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:a7f658e7d2fd5236c13fe33de077b3792108ded21ce3076bfaec0c5dca2dda19` |
| [`limits/chat-stored.descriptor`](limits/chat-stored.descriptor) | chat-stored | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:df4366410e64c0a83b1e6c266b42091c523f70e3b1c110ce5df672a06af8f61b` |
| [`limits/descendant-accounts.descriptor`](limits/descendant-accounts.descriptor) | descendant-accounts | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:7b2e42f258970dbcf51a2dd76f3c7d6ece0d9662da2a24f45f1e5bdb26cd71c9` |
| [`limits/descendant-depth.descriptor`](limits/descendant-depth.descriptor) | descendant-depth | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:ad6a97506e09830d18281b5c5e58a54dfc5c4179bc3e1fef4a7bf1f83a7c1ae9` |
| [`limits/hibernated-disk.descriptor`](limits/hibernated-disk.descriptor) | hibernated-disk | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:12b360821111a7a0d8ffe99b334527e6532b208d5dddc495ecbf4587e38b4df9` |
| [`limits/hibernated-instances.descriptor`](limits/hibernated-instances.descriptor) | hibernated-instances | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:1ed1e774e61d4fc8af729465fb5231789e2a548b2cfcc8932fc1558bde024a3f` |
| [`limits/network-bytes-per-day.descriptor`](limits/network-bytes-per-day.descriptor) | network-bytes-per-day | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:2ca261bca56a4eeb2678c3466c93d32fee0f52c4b552432dd133a630be707d5f` |
| [`limits/network-rate.descriptor`](limits/network-rate.descriptor) | network-rate | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:1d3d0af16d50f776a5e8aea1880fd858117e419638c95a32c20d99e675a3dd5b` |
| [`limits/recursion-hops.descriptor`](limits/recursion-hops.descriptor) | recursion-hops | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:495cc6db38e2b4876f8e23a735c922f3b14358d26040c7291734ecbcee0d8b94` |
| [`networks/all-addresses.descriptor`](networks/all-addresses.descriptor) | all-addresses, *, internet | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:ac948c3e3a152f1a4ba5c41728318484a4a7004a5cb953debe0929dee37260c8` |
| [`networks/celaut-instances.descriptor`](networks/celaut-instances.descriptor) | celaut-instances | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:4596c802a5599a23fe7080807d3f98a6f796834c8b98981cfc0472b6d946460b` |
| [`networks/host-name.descriptor`](networks/host-name.descriptor) | host-name, domain, dns | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:73f4ceaf4897fa1eb9eaef8168889052371ef00b7517da8a2d602f918fde7c1f` |
| [`networks/proof-of-work.descriptor`](networks/proof-of-work.descriptor) | proof-of-work, pow | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:b40e487764ed828b94c8b5c8e1b1b5dcd3608aba2250cfdaea0d430d6d915d00` |
| [`opinion_types/celaut-node-fault.descriptor`](opinion_types/celaut-node-fault.descriptor) | celaut-node-fault, fault report | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:1b3bec88dac3dce11f6c805f69017ec0c2a89357f7ab2f70096f9f905d7a54b9` |
| [`opinion_types/celaut-node-locator.descriptor`](opinion_types/celaut-node-locator.descriptor) | celaut-node-locator, locator, peer source | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:37f183856d56d51b8c27b36788598169c2be354da63eee0add67151c80a8b5f3` |
| [`opinion_types/celaut-node.descriptor`](opinion_types/celaut-node.descriptor) | celaut-node, node | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:5d8475467b19ddb541e45763f996dddd67f3a9a3e91fb08eaf5cc6120615f0ba` |
| [`opinion_types/descriptor-subset.descriptor`](opinion_types/descriptor-subset.descriptor) | descriptor-subset, subset | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:e578284278dafd8117cbccad73393c0bfb0e78bffad437256889e49ecc930dba` |
| [`opinion_types/descriptor-synonym.descriptor`](opinion_types/descriptor-synonym.descriptor) | descriptor-synonym, synonym | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:6eee8d00ec9be7a5b92913ce7ec125f1ed15fe9ace69ce38072bb7bf9230ca4f` |
| [`opinion_types/plain-text.descriptor`](opinion_types/plain-text.descriptor) | plain-text, text | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:e4ad0406c312c9cfcbf4e12642da48eb751e517c4be76c3e886ef2d6137c83e5` |
| [`policies/api_slot/access.descriptor`](policies/api_slot/access.descriptor) | access | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:45e59bc0aad449b8650bf5bea89caa9d077d5ffaf35cdd01366748907ec68cb0` |
| [`policies/api_slot/tunnel_auth.descriptor`](policies/api_slot/tunnel_auth.descriptor) | tunnel_auth | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:f0c820be33edfae8ff2bdc3464db83adf42abae6b7eda5ba9d7b05aa163d03fb` |
| [`policies/api_slot/wake.descriptor`](policies/api_slot/wake.descriptor) | wake | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:30b833010729bdc33ce541200a1e711482d8ea72ae5861583f2d5c80e35c2c38` |
| [`policies/balance_statement_request/remaining-hops.descriptor`](policies/balance_statement_request/remaining-hops.descriptor) | remaining-hops, hops | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:3a7166ac8f2e4db7bcfc7c9d9b248d307562939e1ef7e6ebc10e414eaf7964b4` |
| [`policies/configuration/device-selection.descriptor`](policies/configuration/device-selection.descriptor) | device-selection | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:517b2d6a6cf7284c16d861346c89b6c816098244697aaeb9202d709169df95b2` |
| [`policies/configuration/instance-name.descriptor`](policies/configuration/instance-name.descriptor) | instance-name | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:8a612550a7a280eacacd6eca8bfeb972c0396a51d5ae0d0ef924bc68d04eb0cd` |
| [`policies/container_init/config-file.descriptor`](policies/container_init/config-file.descriptor) | config-file, configuration file, __config__ | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:50de948b14f59530312abcb9d8fc2c0eb004f5b2f4994648b3ba3a9d73983b97` |
| [`policies/container_init/guest-kernel.descriptor`](policies/container_init/guest-kernel.descriptor) | guest-kernel, kernel | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:fa67fe515ef607430b021907a52925a9c56150df0ab0c7fb4b7144200d69ad12` |
| [`policies/container_init/notice.descriptor`](policies/container_init/notice.descriptor) | notice, stop notice, hibernate notice | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:9c32282793d1326c46a9f4be2a140789de3036267e283a22833547d674507382` |
| [`policies/device/attach.descriptor`](policies/device/attach.descriptor) | attach | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:b7696153c44d6513bc489bb523652f358ea0afcd3d24b2d6254b8244db68e54a` |
| [`policies/device/bitstream.descriptor`](policies/device/bitstream.descriptor) | bitstream, fpga | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:a4179b5234aacff3e476a806a9cf9715f8081775ebd1b17712bf664389635f5f` |
| [`policies/device/detach-notice.descriptor`](policies/device/detach-notice.descriptor) | detach-notice | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:166d91323c668efd8f7363106122d31a609d2bb24de02f644f00b993456dd386` |
| [`policies/device/link.descriptor`](policies/device/link.descriptor) | link | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:daec7ea1e3ea104b214f61cc03314f35361f9e4a3d6786422fc5cd55c3f06cb5` |
| [`policies/filesystem_entry/share.descriptor`](policies/filesystem_entry/share.descriptor) | share | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:9b626e6983b0a37caf0f49721b714e6394037a1d28b2eec891443b213f0ae389` |
| [`policies/filesystem_root/entry_metadata.descriptor`](policies/filesystem_root/entry_metadata.descriptor) | entry_metadata | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:5f14aaed527eb887d88cddfe7121379c1270231dc81945ca460272dfb7fcc6be` |
| [`policies/filesystem_root/read_mode.descriptor`](policies/filesystem_root/read_mode.descriptor) | read_mode | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:e54924ae6e5406f00d9c9d73f264519a8932343b2bb1506a3186526f8c2203f2` |
| [`policies/network/template.descriptor`](policies/network/template.descriptor) | template | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:a96162af5a8e52b89c5416240e71e20dcb8e1d9f16127de76ea4936e88b68367` |
| [`policies/recursion_guard/remaining-hops.descriptor`](policies/recursion_guard/remaining-hops.descriptor) | remaining-hops, hops | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:3a7166ac8f2e4db7bcfc7c9d9b248d307562939e1ef7e6ebc10e414eaf7964b4` |
| [`policies/tunnel_request/receipts.descriptor`](policies/tunnel_request/receipts.descriptor) | receipts, tunnel receipts, checkpoints | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:c26387e287d922b720c47856c377f6118449baac34569e4d556a4c9b57fe1b64` |
| [`policies/tunnel_request/remaining-hops.descriptor`](policies/tunnel_request/remaining-hops.descriptor) | remaining-hops, hops | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:3a7166ac8f2e4db7bcfc7c9d9b248d307562939e1ef7e6ebc10e414eaf7964b4` |
| [`prices/node/build.descriptor`](prices/node/build.descriptor) | build, build_mu | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:757ff71764805ea8a9e3edff9345464d256a7e20a80852563dc0094ccf56dfb6` |
| [`prices/node/cpu-time.descriptor`](prices/node/cpu-time.descriptor) | cpu-time, cpu_mu_per_vcpu_hour | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:25d41af45e127f40f95654e2a8f37ed0185b6d61527f314663c2ec6bad98023e` |
| [`prices/node/device-time.descriptor`](prices/node/device-time.descriptor) | device-time | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:9f05f0e378d5b96d1d6b2b625b08a627cb6b3235fdd790d6baf72ddc8a0cfa69` |
| [`prices/node/disk-time.descriptor`](prices/node/disk-time.descriptor) | disk-time, disk_mu_per_gib_hour | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:09ed66b26f4d1986c3e6c4352b67102e3e0f6f7e34b858acda9128a26c7458b0` |
| [`prices/node/kept-state.descriptor`](prices/node/kept-state.descriptor) | kept-state, hibernated disk | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:a60cdd4dc945858a9562d140c33f0f31f824a44cf60d9ca8b786f4273669a6ef` |
| [`prices/node/memory-time.descriptor`](prices/node/memory-time.descriptor) | memory-time, ram_mu_per_gib_hour | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:c1231d3c5acce5a7b72e4c8f20444a27efc4621136f7d47c33655e768b356105` |
| [`prices/node/modify-resources.descriptor`](prices/node/modify-resources.descriptor) | modify-resources, modify_resources_mu | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:dd5d8d02cf38924556c281a6c4d2d4694822231f18a105af708574e32078bb80` |
| [`prices/node/network-bytes.descriptor`](prices/node/network-bytes.descriptor) | network-bytes, net_mu_per_gib | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:20a9b41b7a822ac53dba0da057e377a967a5d552b5784270053f5410559682db` |
| [`prices/node/statement-query.descriptor`](prices/node/statement-query.descriptor) | statement-query, statement_query_mu | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:d58fcf364424ac53d9d3bd856944184dbadc577179e7697fb0bf48d8339858b0` |
| [`prices/node/statement-row.descriptor`](prices/node/statement-row.descriptor) | statement-row, statement_row_mu | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:93ca646ccd325ca848aeeae6c644b9f3969fe5e504d4463bd0521405f053387d` |
| [`prices/node/tunnel-open.descriptor`](prices/node/tunnel-open.descriptor) | tunnel-open, tunnel_open_mu | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:b7d7517cfe8c354e337c1fcde802892dfa18d838b6076fa947d66891616c5a34` |
| [`prices/service/call.descriptor`](prices/service/call.descriptor) | call, mu_per_call | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:ae3ac43b36e34c830615f482d3ddc6158a6015c4ee7427be8d71dd4f9d9acf62` |
| [`prices/service/unlimited-hour.descriptor`](prices/service/unlimited-hour.descriptor) | unlimited-hour, mu_per_hour | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:74ce1ab1e1bcf1a92c349ec83ede2512594972135252d7f9a055acc31036e90f` |
| [`proof_of_work/blake2b-trailing-zeros.descriptor`](proof_of_work/blake2b-trailing-zeros.descriptor) | blake2b-trailing-zeros, blake2b | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:2d9ba5f46ece50352c8cc12a309797e0bdeb76d135a66189e11867a9e2a9cf4f` |
| [`proof_of_work/leading-zero-bits.descriptor`](proof_of_work/leading-zero-bits.descriptor) | leading-zero-bits | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:286390860b5d0201704e8f460996d58e081984a848817c5a4d7eacc20358ad66` |
| [`protocols/address/bee-rpc.descriptor`](protocols/address/bee-rpc.descriptor) | bee-rpc | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:7e9a9d4f22e650fb920e176e2e97c5820bc8b0f8d72ee567d3f32bc5cf445298` |
| [`protocols/address/celaut-gateway.descriptor`](protocols/address/celaut-gateway.descriptor) | celaut-gateway | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:9d074d94b278c79f48e52fc3e6e4992e19b46f29ad1fef733674159f7f42ed87` |
| [`protocols/address/ergo-p2p.descriptor`](protocols/address/ergo-p2p.descriptor) | ergo-p2p | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:544a26835eda5da6ce7a583a44097a565fff48d240a7aea6116394683723e0bf` |
| [`protocols/address/ergo-rest.descriptor`](protocols/address/ergo-rest.descriptor) | ergo-rest | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:651513d143ec778ca7aa72c5c44cd2a5fbacc8f8934140df5711ff4f5fe349e2` |
| [`protocols/address/grpc.descriptor`](protocols/address/grpc.descriptor) | grpc | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:0774a6b041f5f5cbc940359ac990b6236617b8704cea8e5d61b1f15248a0c928` |
| [`protocols/address/http2.descriptor`](protocols/address/http2.descriptor) | http2 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:e7c186bd091e590f88aa6bbea5e0109abb10bc256deba027a29b4cf6aeb6dcce` |
| [`protocols/address/tcp.descriptor`](protocols/address/tcp.descriptor) | tcp | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:5bebdfd490bbd3021505f0fdcbac518ea97e2910e6b7223355bc1e3f95a0afe8` |
| [`protocols/address/tls.descriptor`](protocols/address/tls.descriptor) | tls | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:296ff72580e0dd94f88863bba593806b87ab3672a846050ff886aaef6a7b4174` |
| [`protocols/address/tor-onion-v3.descriptor`](protocols/address/tor-onion-v3.descriptor) | tor-onion-v3 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:b9060a9180b04f7617f9f26fe1ff390018dc38b7a21fa7fe15f0e6d5cc1eb966` |
| [`protocols/address/udp.descriptor`](protocols/address/udp.descriptor) | udp | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:25d29b294d160e1648997ba9b36d52dcae91c5ed45459ef5c290b12c896646ea` |
| [`quantities/benchmarks/float-ops.descriptor`](quantities/benchmarks/float-ops.descriptor) | float-ops, flt_ops_per_sec | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:bd8f935d5f40847c33c4251efbab8353bf10ebbc00829e8ce428a186136fa076` |
| [`quantities/benchmarks/int-ops.descriptor`](quantities/benchmarks/int-ops.descriptor) | int-ops, int_ops_per_sec | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:33f3059722900d0b88f493c49bf4c7f8254ded1b82158748e391aa6583ca5576` |
| [`quantities/benchmarks/memory-bandwidth-1gib.descriptor`](quantities/benchmarks/memory-bandwidth-1gib.descriptor) | memory-bandwidth-1gib, mem_bandwidth_1gib_bytes_per_sec | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:f80cf34583dbe96dfe129d2155e98fac75344483acf6b5ee989452f0d2df75a4` |
| [`quantities/benchmarks/memory-bandwidth-256mib.descriptor`](quantities/benchmarks/memory-bandwidth-256mib.descriptor) | memory-bandwidth-256mib, mem_bandwidth_256mib_bytes_per_sec | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:b22f4754225d1fd656146ba440017d05a3122a82f4fde510269a4ed283930ce9` |
| [`quantities/benchmarks/memory-bandwidth-64mib.descriptor`](quantities/benchmarks/memory-bandwidth-64mib.descriptor) | memory-bandwidth-64mib, mem_bandwidth_64mib_bytes_per_sec | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:181d409b1ed72c7115e901ab058073feca438615471de6fc0acf4a6d4f502dd6` |
| [`quantities/benchmarks/sha256-hashes.descriptor`](quantities/benchmarks/sha256-hashes.descriptor) | sha256-hashes, sha256_hashes_per_sec | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:94eb470d23687caa2462b7e59959870a33c4aaee722405b934641efe08cce35a` |
| [`quantities/resources/cpu.descriptor`](quantities/resources/cpu.descriptor) | cpu, vcpu, cores | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:debe93c6eb4f7ced03c0facc976639743ceb68ae38679881ca078c03581ba735` |
| [`quantities/resources/device-memory.descriptor`](quantities/resources/device-memory.descriptor) | device-memory, vram | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:90b04b835bcfd3da418698c6fe7b46210ac3594856a90ca0b739a02661763a08` |
| [`quantities/resources/disk.descriptor`](quantities/resources/disk.descriptor) | disk, disk space, root filesystem | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:64d98bd63dee205ea7e738511d0c6fa3500c460124327a015e6da365d4885204` |
| [`quantities/resources/memory.descriptor`](quantities/resources/memory.descriptor) | memory, ram | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:91976a649cbd80dd2480d626a7a87895f2011b3188f348b7e7ed8d76a3fcaaa1` |
| [`schemas/celaut.Amount.descriptor`](schemas/celaut.Amount.descriptor) | celaut.Amount | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:4ec5bc8b59a2de02cf3d0df062296e20ca828be122109f0ddf91819cc815a976` |
| [`schemas/celaut.ArchitectureResources.descriptor`](schemas/celaut.ArchitectureResources.descriptor) | celaut.ArchitectureResources | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:f1e53ec31894eda70ea3472cd00acbf65de30f8868c664b84e968c5d98f1235a` |
| [`schemas/celaut.BalanceMovement.descriptor`](schemas/celaut.BalanceMovement.descriptor) | celaut.BalanceMovement | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:cd0106456fab4852d8bb1b85289562382410978b7e868f818cc830408ad18b51` |
| [`schemas/celaut.BalanceStatement.descriptor`](schemas/celaut.BalanceStatement.descriptor) | celaut.BalanceStatement | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:70414bc01ecf75f617220b5a4af8c4f8710c295a72c95a77defdef73277ec3ff` |
| [`schemas/celaut.BytesKeyValue.descriptor`](schemas/celaut.BytesKeyValue.descriptor) | celaut.BytesKeyValue | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:d7fa4b3c2cfcea809365104599849a56da4b6736d4b8da72a6409419665ed657` |
| [`schemas/celaut.Client.descriptor`](schemas/celaut.Client.descriptor) | celaut.Client | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:e2512aa6449899bc7d8a95054f803dbf272c7ea3247022bcbde634575b4912d4` |
| [`schemas/celaut.Contract.descriptor`](schemas/celaut.Contract.descriptor) | celaut.Contract | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:2ee72c3c4934afb66fb95877f0ede203e796985a6650e8e85bd65d41a0b07a30` |
| [`schemas/celaut.ContractRate.descriptor`](schemas/celaut.ContractRate.descriptor) | celaut.ContractRate | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:c46c57f2093101090d27ae935c9f22492628dfc1b11cf9c1ab3b86898a8e0eed` |
| [`schemas/celaut.Descriptor.descriptor`](schemas/celaut.Descriptor.descriptor) | celaut.Descriptor | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:dad68669bc97c3700aa944bb98f1e8ba1cbb2dd0bd328a3c671b18bf7de7c8e2` |
| [`schemas/celaut.DescriptorKeyValue.descriptor`](schemas/celaut.DescriptorKeyValue.descriptor) | celaut.DescriptorKeyValue | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:0ae6aa264b75752ef4eb91d4f90441f915c16d2dd6596520cc36434991a450fd` |
| [`schemas/celaut.Device.descriptor`](schemas/celaut.Device.descriptor) | celaut.Device | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:c01665a8f781f134b9f485c56a4139cf815c08e2da70f331511295800a6178a7` |
| [`schemas/celaut.EstimatedCost.descriptor`](schemas/celaut.EstimatedCost.descriptor) | celaut.EstimatedCost | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:ace73868ffe4c7b521c280bc04c2cce477f4eafe414b4481d67644a9198d960c` |
| [`schemas/celaut.EventChain.descriptor`](schemas/celaut.EventChain.descriptor) | celaut.EventChain | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:10353d4dd1c030491ea518ead85cd03488a41253e8a2723e8c7da5e91a5c5dc7` |
| [`schemas/celaut.FormalPart.descriptor`](schemas/celaut.FormalPart.descriptor) | celaut.FormalPart | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:0d778764352317923ce03d0ebb12e5a5a3f30960a9a4727e0e1d70c9ecb5edc2` |
| [`schemas/celaut.Hash.descriptor`](schemas/celaut.Hash.descriptor) | celaut.Hash | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:459b2a88c7b84b3094f18bc1ae56e4a7b9a723a623e2ada54d6f7e7323cd088f` |
| [`schemas/celaut.Layer.descriptor`](schemas/celaut.Layer.descriptor) | celaut.Layer | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:45de125eb69e20a8bfc4159deeb2dff59789c5b5775012ba8de5f96fb04189e6` |
| [`schemas/celaut.Limit.descriptor`](schemas/celaut.Limit.descriptor) | celaut.Limit | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:42fd1c950841078fd5c247af8bd05d8805b74ca323e3de00b32008279b1e5d80` |
| [`schemas/celaut.Peer.descriptor`](schemas/celaut.Peer.descriptor) | celaut.Peer | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:ed35c173d2f4f4ddd0a2759ed804643d2f162c15c993a7425db06a9e9f7e3745` |
| [`schemas/celaut.Policy.descriptor`](schemas/celaut.Policy.descriptor) | celaut.Policy | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:2e11a896b67becfaf0018f74ba7a912eb8e4e34ec93412a9c45cf8dfc920b23d` |
| [`schemas/celaut.Quantity.descriptor`](schemas/celaut.Quantity.descriptor) | celaut.Quantity | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:a97e68970d60496ce50f8c629c95c893dfd870f1caa6c91f80e27a2031b1c2ec` |
| [`schemas/celaut.Rate.descriptor`](schemas/celaut.Rate.descriptor) | celaut.Rate | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:acf115188ee62ad4ea6fe32110c4d0f638e5694bf7d97e971cb5ceb6ba053e3f` |
| [`schemas/celaut.ReputationOpinion.descriptor`](schemas/celaut.ReputationOpinion.descriptor) | celaut.ReputationOpinion | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:8e4e970c8facd28ea403377d2d4aa7b13f34d7f5802b92e65a84edfdf68cfcb9` |
| [`schemas/celaut.ReputationProof.descriptor`](schemas/celaut.ReputationProof.descriptor) | celaut.ReputationProof | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:4ff4c7118ce8c264c62e7b2295b932a892b6fc7f259c1b3f462be0544ac21380` |
| [`schemas/celaut.Service.Api.Slot.descriptor`](schemas/celaut.Service.Api.Slot.descriptor) | celaut.Service.Api.Slot | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:6fcebed0a9b621796cc019c1ad4fffaf6706dd9a5fee13484bd0d6740997d331` |
| [`schemas/celaut.Service.Api.descriptor`](schemas/celaut.Service.Api.descriptor) | celaut.Service.Api | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:a4d54096e17e4c6d85689b8aea39936c2213c14ce0f25c62ed1485398ead512c` |
| [`schemas/celaut.Service.Container.Init.descriptor`](schemas/celaut.Service.Container.Init.descriptor) | celaut.Service.Container.Init | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:d40f4a0e1428af4971e2b918687e74ae544a071b862ce4f2d0421a095bb17189` |
| [`schemas/celaut.Service.Container.Resources.descriptor`](schemas/celaut.Service.Container.Resources.descriptor) | celaut.Service.Container.Resources | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:f5ebe73bc117542ed6f7720481f72e803cc49778c87b8c215378aa650b668095` |
| [`schemas/celaut.Service.Container.descriptor`](schemas/celaut.Service.Container.descriptor) | celaut.Service.Container | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:0894b8d48af1300f05ea0936e1fa84465120829a1ca90935acccdc16aa2c7907` |
| [`schemas/celaut.Service.Network.descriptor`](schemas/celaut.Service.Network.descriptor) | celaut.Service.Network | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:a9c0b0d1aab5550cdccf768d84bb128dd9f076012e53420f37da64373bf12615` |
| [`schemas/celaut.Service.descriptor`](schemas/celaut.Service.descriptor) | celaut.Service | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:bf093e00b5df8ea401da499390f6b7bc962b94e7f36b6db87af3b3c35678957f` |
| [`schemas/celaut.Signed.descriptor`](schemas/celaut.Signed.descriptor) | celaut.Signed | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:da6a4dc4dd2d9dae8207a1a3892bb371c48aaa1dfb935cbf724920fb975f237b` |
| [`schemas/celaut.StartReceipt.descriptor`](schemas/celaut.StartReceipt.descriptor) | celaut.StartReceipt | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:42450c586d2476a9d7187ce9afa0ff80020ff59d6a3abf4b566232e5547cb0bc` |
| [`schemas/celaut.TunnelCheckpoint.descriptor`](schemas/celaut.TunnelCheckpoint.descriptor) | celaut.TunnelCheckpoint | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:5262c109fac83f86f298f3fe43855b88c1c30d664d70b1670a2df86f0c961a5a` |
| [`schemas/celaut.Uri.descriptor`](schemas/celaut.Uri.descriptor) | celaut.Uri | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:12054567918713bc1186ae5b46df4b5f02fbd502282e4ec7e2f2aba31629f1c2` |
| [`schemas/celaut.chat.ChatEntry.descriptor`](schemas/celaut.chat.ChatEntry.descriptor) | celaut.chat.ChatEntry | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:6de532009c3f5d90907e560e47dea509c9266f83a141c9e302cf6641e25ae0c0` |
| [`schemas/celaut.observe.ObserveCheckpoint.descriptor`](schemas/celaut.observe.ObserveCheckpoint.descriptor) | celaut.observe.ObserveCheckpoint | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:26b745c57283b2ef50622b297367a6f80f0c578624197db7b09d90034693b738` |
| [`signatures/schemes/ed25519.descriptor`](signatures/schemes/ed25519.descriptor) | ed25519 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:b82c63e3c2e22b0ae58bba9a002e2c862573306ef7c17df80e93f90db2dcc3c5` |
| [`terms/conditions/closed-growth.descriptor`](terms/conditions/closed-growth.descriptor) | closed-growth | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:7cd7e3019e2ebd68403bebf3fd32d05daa0a86f309715db724f0e734f5136ea0` |
| [`terms/conditions/disk-over-at-most.descriptor`](terms/conditions/disk-over-at-most.descriptor) | disk-over-at-most | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:db0e5392da722f48a5f4c81c1ee7e7f08da51fa98655ded9ca260af7cf2e0f44` |
| [`terms/conditions/hibernated-reclaim.descriptor`](terms/conditions/hibernated-reclaim.descriptor) | hibernated-reclaim | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:28143a9d5b29cd9e63f275f826ed528b2ef67a6efef171a3e05b504e91c0fdd6` |
| [`terms/conditions/on-close.descriptor`](terms/conditions/on-close.descriptor) | on-close, on_close | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:babdaf1b1bbb0cf629a574eca99e691f3da5ae50184398050b03abbd1f075842` |
| [`terms/conditions/scarcity-curve.descriptor`](terms/conditions/scarcity-curve.descriptor) | scarcity-curve, scarcity_curve | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:6ef1e94d02709ef544a33a08f3836370056dcd3ba1bb0bc4ce77e6450edea47d` |
| [`terms/conditions/schedule.descriptor`](terms/conditions/schedule.descriptor) | schedule, activity window | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:65188401e461ab675da801403ad8b216f597f94f35853fb4af609b4945dd3373` |
| [`terms/promises/device-wipe.descriptor`](terms/promises/device-wipe.descriptor) | device-wipe | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:f9e6205a8143825da35af5db61348d11e9a325dac08232c397c98b9e648d975b` |
| [`terms/promises/free-below-load.descriptor`](terms/promises/free-below-load.descriptor) | free-below-load, free_while_scarcity_below | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:808cb2f051121664fdf5260a42d446231334518ea8b87ec22b6f1e5e81456fed` |
| [`terms/promises/hibernated-grace.descriptor`](terms/promises/hibernated-grace.descriptor) | hibernated-grace, suspended_grace | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:b4207ed6949a1c3caacffa511de11efbcd02a22441bcdc69f380e111dc2f97bf` |
| [`terms/promises/launch-load.descriptor`](terms/promises/launch-load.descriptor) | launch-load, launch_scarcity | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:8bd87ee5291da8f242ec71aaa2ce00001a985e6709e70cdb6841b0ef4be050a8` |
| [`terms/promises/new-client-credit.descriptor`](terms/promises/new-client-credit.descriptor) | new-client-credit, credit_mu_per_new_client | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:96708dabd76c2da9f228e92789f49b9f487b7f9d3ed9e402d66974d249a1988e` |
| [`terms/promises/price-bound.descriptor`](terms/promises/price-bound.descriptor) | price-bound, price_bounded, price_volatility | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:603f5c09cf9ad2566c5163bec34036bdb26eba69849475b6b7d24515a222f787` |
| [`terms/promises/scarcity-max.descriptor`](terms/promises/scarcity-max.descriptor) | scarcity-max, scarcity_max_multiplier | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:ff67e28fdadc2dd90bd95db36eec58ff3933295145d20a6dccad1e29c4136915` |
| [`terms/promises/share-cost.descriptor`](terms/promises/share-cost.descriptor) | share-cost | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:ddaf83298b72c38f58c56534ee6fffb97fad87940b87b48a68b6464d22c70d02` |
| [`terms/promises/share-lifetime.descriptor`](terms/promises/share-lifetime.descriptor) | share-lifetime | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:b10fba6e53f92474f48c8d797fc3b9813fe83c3c476dc760c33311e4ef65dcf3` |
| [`terms/promises/statement-retention.descriptor`](terms/promises/statement-retention.descriptor) | statement-retention, retention_days | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:3bd9e9229d10520ac22eb506458045c91971c30124cba5ca03c553cfd6f591f4` |
| [`terms/promises/stop-notice.descriptor`](terms/promises/stop-notice.descriptor) | stop-notice, stop_grace | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:4845e1d5b3f0a7806b842acc50de02190244d996002e3a8b81c452732e7b2dbf` |
| [`terms/promises/wake-failure-grace.descriptor`](terms/promises/wake-failure-grace.descriptor) | wake-failure-grace, revive_failure_grace | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:72c033d8c2d634b187ad49e073cdbfec912724ce6599bb03baddaf609d8c9240` |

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
| the documents of the source files | `src/identity/protocol_schema.py:109` writes lines of structure (`schema.<name>=<num>:<cardinality>:<type>,...`) | Documents of `documents/`: `celaut.proto`, `buffer.proto`, the files of `extensions/`, the specification of the language of protobuf version 3 and of its encoding, and the specification of ASD-STE100 (`prose-language`). The script `contract/scripts/schemas.py` writes the extracts of the source files (`schemas/REASON.md`). |
| `service` | New | For `Service.schema`. |
| `peer`, `estimated-cost`, `start-receipt`, `tunnel-checkpoint`, `balance-statement`, `reputation-proof`, `client`, `observe-checkpoint` | Today each signed type has a text prefix (`celaut-price-offer:`, `celaut-execution-receipt:`, ...; `node_identity.py:63-91`) | One for each signed type, for `Signed.Body.context`. |
| chat entry | prefix `celaut-chat-signature:` | The contract has no type for it yet. |
