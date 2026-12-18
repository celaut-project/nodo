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
| [`architectures/linux-amd64.descriptor`](architectures/linux-amd64.descriptor) | linux-amd64, linux/amd64, amd64, x86_64 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:488cb5ffca44dd7d72ccc9d252622d858122ccbcc179c59d6dcc63d2c0c8f6c9` |
| [`architectures/linux-arm64-any-page.descriptor`](architectures/linux-arm64-any-page.descriptor) | linux-arm64-any-page, linux/arm64 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:714992b9a9fe885c6607ce4ad6dade03b1fab438e17bb0788ae39891cdc54688` |
| [`architectures/linux-arm64.descriptor`](architectures/linux-arm64.descriptor) | linux-arm64, linux/arm64, arm64, aarch64 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:2635f1e3beadb50ca931c6f2850bcfd24a785bd5e5d32fe0b548ad9226cab1d9` |
| [`balance_movements/build.descriptor`](balance_movements/build.descriptor) | build | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:414d52592a95118383a80bc8f2f4f20fc44fc3636f3476faf45de5949204d0c5` |
| [`balance_movements/child-bound.descriptor`](balance_movements/child-bound.descriptor) | child-bound, child bound | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:2a864780b8159a2978556075bb79aa8ee9bd535de87dcc896b7d2bf1ad7e9c7b` |
| [`balance_movements/child-start.descriptor`](balance_movements/child-start.descriptor) | child-start, child start | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:4fe11c437a415d8554ba09a63dd13f756a5d6461592899d742818c28bc4abf58` |
| [`balance_movements/credit.descriptor`](balance_movements/credit.descriptor) | credit | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:51a8a2915d9461d1ab0ae70872940334ecf337d294cc4371181d18d7c26d5f41` |
| [`balance_movements/debit.descriptor`](balance_movements/debit.descriptor) | debit | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:50ebc0552b79b8b306d95fcbbe339752914b8c7373adc2a3245e4905fa44d902` |
| [`balance_movements/deposit.descriptor`](balance_movements/deposit.descriptor) | deposit | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:4643d470d7f682ebc4a0bf166892dd7c68696acdef4cb8dbcdea32d23167dc6c` |
| [`balance_movements/hibernate.descriptor`](balance_movements/hibernate.descriptor) | hibernate | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:b0a65d8d5539373b9a55289dcdd6b3efd39a5482c31134725224785a3585de16` |
| [`balance_movements/maintenance.descriptor`](balance_movements/maintenance.descriptor) | maintenance | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:9f55bf0f425d431cadccbd5afb8b1c0634a8a14c5f4d975c7834fb573f9a7ef6` |
| [`balance_movements/refund.descriptor`](balance_movements/refund.descriptor) | refund | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:96f7567629adb96ed9c288033563bea7a9d42fdbcda64c163368194daae9e458` |
| [`balance_movements/resource-change.descriptor`](balance_movements/resource-change.descriptor) | resource-change, resource change | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:fa0b5f1345aadc50d2a43f42f44ca14012c635f020be37945e4ab7fdc51ad2c2` |
| [`balance_movements/start.descriptor`](balance_movements/start.descriptor) | start | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:bbc399d656b0b15a51000edf8ebbc86ef67d6128b8b67d8c69b4950774dcb62b` |
| [`balance_movements/statement-query.descriptor`](balance_movements/statement-query.descriptor) | statement-query, statement query | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:4e315d27ec0cabd82ee5b7a71d9b82b1440a02e1120ccd71cb93d20af3ebdf1b` |
| [`balance_movements/stop.descriptor`](balance_movements/stop.descriptor) | stop | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:1c0da6ea3d4848c171e4d7d649cf90bb03f87e9a3c09fc4322015e785201d669` |
| [`balance_movements/top-up.descriptor`](balance_movements/top-up.descriptor) | top-up, top up | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:4491262ffd9fcf76a6bf1e20cb02a3748af3fd90d78cbf90985e951cf7cf7909` |
| [`balance_movements/tunnel.descriptor`](balance_movements/tunnel.descriptor) | tunnel | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:d4ab08aae5c33fd8fd8de0050150150557e50ff34e47f435159083ec3ff053dc` |
| [`balance_movements/wake.descriptor`](balance_movements/wake.descriptor) | wake | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:ee8ecff9008329087e76542c4eed67f2d68f9451d5dd79e8941583ac4db3da7a` |
| [`balance_movements/withdrawal.descriptor`](balance_movements/withdrawal.descriptor) | withdrawal | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:57ef73a55f712555ce978032232af33a4a9036d6f157049c1600b85e4dc70a00` |
| [`classes/architecture.descriptor`](classes/architecture.descriptor) | architecture, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:ca85adb32f183d9c7647b9bcb90fcdcce18b009510f0cff2cd3b73a3c56add1e` |
| [`classes/benchmark.descriptor`](classes/benchmark.descriptor) | benchmark, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:b801e89cba536b4b3735c5f6a966e6902a4200d82b697a98941e4cdfa9ba826b` |
| [`classes/concept.descriptor`](classes/concept.descriptor) | concept, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:19a4b3a1b86d450be9fa96c701f147c9a27ac67cc03abbd3d92378e534352dee` |
| [`classes/condition.descriptor`](classes/condition.descriptor) | condition, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:6ec4dadcc4649d7c7dcf3ec6536e7e0952dbda444c9942232a85815e364978aa` |
| [`classes/domain.descriptor`](classes/domain.descriptor) | domain, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:d351229dcdfc0610d8d21a4444518b08b18d19cb77aa17052dd0c22da8597113` |
| [`classes/fact.descriptor`](classes/fact.descriptor) | fact, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:6753a969a3272c45690e1af1032d35d908297f3306ceb616d5816b78bd26c1e5` |
| [`classes/fault-reason.descriptor`](classes/fault-reason.descriptor) | fault-reason, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:61951350fc3e6b717dd53e8ab2aa8bf27c5ad341bdc63d89b6d9fdd3d669b148` |
| [`classes/format.descriptor`](classes/format.descriptor) | format, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:73a9e3841b76647b6cc0d99f6861a69247b2664994054324137f15e814277343` |
| [`classes/layer.descriptor`](classes/layer.descriptor) | layer, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:9e198d25615cae35ee3d12d443deecb3a8715348de0bdc58e793bf8964102819` |
| [`classes/ledger.descriptor`](classes/ledger.descriptor) | ledger, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:6a633f84e18336fc695d240114fa9045c10eadd172dac4d4d2f1e77a60acdc93` |
| [`classes/lexicon.descriptor`](classes/lexicon.descriptor) | lexicon, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:8bb3ee4550ba0fe55e5f3e32e1ba3501e438120a84dcc70e3bad2de703918b3f` |
| [`classes/limit.descriptor`](classes/limit.descriptor) | limit, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:868b612f80832fff39edcc7510f48e869aa76df0b7267992fd50dec703871f54` |
| [`classes/movement-kind.descriptor`](classes/movement-kind.descriptor) | movement-kind, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:917bd21dfdcdf6035c6180b2056f67b5d4d0d18f01903a5c51302b17bd087a6c` |
| [`classes/opinion-type.descriptor`](classes/opinion-type.descriptor) | opinion-type, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:8fcfbd3922382d43a54773b3e4b5f96ee18ca33fa7e5d74b64d9db289331de31` |
| [`classes/payment-protocol.descriptor`](classes/payment-protocol.descriptor) | payment-protocol, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:ed3d97bdd7efcd8543dac41e2264b4e2ea7e5e4ecc942809ae100afaf3f5fa49` |
| [`classes/promise.descriptor`](classes/promise.descriptor) | promise, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:f3604f886e9b74426563bbc6cd99beae2d4dc4aced927d6df551f4be4c3f86e5` |
| [`classes/proof-of-work.descriptor`](classes/proof-of-work.descriptor) | proof-of-work, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:a30b759cc5dbc724e437fe5b6f86f70bdfc029b33f3b38bacb7ddff38c9ec697` |
| [`classes/rate.descriptor`](classes/rate.descriptor) | rate, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:bb2dc237963e555310b05674eab60650dbdbc356f636edf7db3273d0bbca9930` |
| [`classes/reputation-protocol.descriptor`](classes/reputation-protocol.descriptor) | reputation-protocol, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:6f6865f760fda0f4e842b30760f17bed2fb63c092821f9cce118791adac03bdc` |
| [`classes/resource.descriptor`](classes/resource.descriptor) | resource, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:18e1da75736b88982d0eeae3566a1d02734d6adddf3e2c37c6061b26c648c7d3` |
| [`classes/schema.descriptor`](classes/schema.descriptor) | schema, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:fc201effc91729ba423535d5e39b81129a52b1a201c7b52823c2e4f662d161e0` |
| [`classes/setting.descriptor`](classes/setting.descriptor) | setting, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:59bf59242251a8d610f8c202a4419c893c7275113b9e7ab83472ad64893e9d4e` |
| [`classes/signature-scheme.descriptor`](classes/signature-scheme.descriptor) | signature-scheme, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:0ac652a2991e46a8f2910bfe48716ef6dc6169091447848d7fc97e0ddf293427` |
| [`classes/source.descriptor`](classes/source.descriptor) | source, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:30cb1b03b54889aefcd8e28dd7a6104fbcdeb2cfbb17e1be2400d0d9be70c734` |
| [`concepts/armv8.0-a.descriptor`](concepts/armv8.0-a.descriptor) | armv8.0-a, aarch64-baseline | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:bed9878e9703f1cb7b222ec1b64d1a400ef61647956d1a3a7a3f137765008907` |
| [`concepts/bitcoin-proof-of-work.descriptor`](concepts/bitcoin-proof-of-work.descriptor) | bitcoin-proof-of-work, sha256d-pow | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:47bbe87da03e1d6e9ad752e4dae0b0aba585e4328f3e0ee1dc22a0a18d73b8f4` |
| [`concepts/block-device.descriptor`](concepts/block-device.descriptor) | block-device, disk | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:2fa490cee2fbaa4ef416c071f0b8ae246b550b60248b993ea9434f9192f74477` |
| [`concepts/core.descriptor`](concepts/core.descriptor) | core, virtual cpu | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:014fac97eb34b43f340b07690d19a9a86826beb48ee41fe0a60bc516915bd163` |
| [`concepts/ergo-proof-of-work.descriptor`](concepts/ergo-proof-of-work.descriptor) | ergo-proof-of-work, autolykos2 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:372beda4a164ee1df602e8a9d0f78a45b57c48190b9c721e62b1c99ebafd395a` |
| [`concepts/instance.descriptor`](concepts/instance.descriptor) | instance | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:1f3eefe35e8837c56810ba3b79e13c577d470b03a35690657ef22d6d6e8611dc` |
| [`concepts/ledger.descriptor`](concepts/ledger.descriptor) | ledger | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:52c9a5996bcca0426271a486426756c806e200fc2f9901db9f481e95650650b7` |
| [`concepts/linux-kernel-image-arm64.descriptor`](concepts/linux-kernel-image-arm64.descriptor) | linux-kernel-image-arm64, image | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:e0e8ddec0193810cb5da5402d3e0f76b951a8c76ff37cb0fbddcc07c861b6852` |
| [`concepts/linux-kernel-image-x86-64.descriptor`](concepts/linux-kernel-image-x86-64.descriptor) | linux-kernel-image-x86-64, bzimage | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:c3c3541b7167476e6ee53e97a1116a5335e031d87066355493c156d85b41aae3` |
| [`concepts/linux-syscalls-aarch64.descriptor`](concepts/linux-syscalls-aarch64.descriptor) | linux-syscalls-aarch64 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:43fbae49ac9fa7daf3d8d1b63bccfbf03752e731b612caf68d8209d31c6d407a` |
| [`concepts/linux-syscalls-x86-64.descriptor`](concepts/linux-syscalls-x86-64.descriptor) | linux-syscalls-x86-64 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:9bc9efeca29a116f605817eae8cb23331259df40a39b87a8605398f693c9472d` |
| [`concepts/movement.descriptor`](concepts/movement.descriptor) | movement | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:cfec69eb659dc03c958f4097f9526c88c0032d56b966c11a76f6745e1b4e7307` |
| [`concepts/node.descriptor`](concepts/node.descriptor) | node | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:0a50168cdfabefa718bf042afaec492956147f54ff0f9a52e67b0c4fc933bb69` |
| [`concepts/pci-function-id.descriptor`](concepts/pci-function-id.descriptor) | pci-function-id, pci-id | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:5477efca7bb757a7da76d5e3b0c55086278a2045a3e54f83c77103d69d41bb10` |
| [`concepts/ram.descriptor`](concepts/ram.descriptor) | ram, memory | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:e38613d3aa38913222430791282812c62ee89690c0274779ce064df414db9c2c` |
| [`concepts/service.descriptor`](concepts/service.descriptor) | service | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:dadbe38bbf089eed3c994203a074ac01d9179f8a451093136b87d60b91855f5c` |
| [`concepts/usb-device-id.descriptor`](concepts/usb-device-id.descriptor) | usb-device-id, usb-id | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:02cf055255b3ecbaf929f462bfff607c26d2e3e8889a5fe4360248ef3d3ad559` |
| [`concepts/utc.descriptor`](concepts/utc.descriptor) | utc, coordinated universal time | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:76a52db5f58b92e7888d3bb57aabfc42e7f05cca4e64f11386e44e19cd82435b` |
| [`concepts/utf-8.descriptor`](concepts/utf-8.descriptor) | utf-8 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:efcd758625ba7ae818287f7d1a6f95a1069e22e865ea22d24b9c5e612a6532f2` |
| [`concepts/virtual-machine.descriptor`](concepts/virtual-machine.descriptor) | virtual-machine, guest | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:8e23c6bcdbef05da90e2266becc89b514d05dfb819409c8a35f90a5c8485e962` |
| [`concepts/x86-64-v1.descriptor`](concepts/x86-64-v1.descriptor) | x86-64-v1 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:42e0b00bb492e823bc76de86a0cf47f857074b559153fc08cfcf3373f013beba` |
| [`contracts/payment/bitcoin-p2wpkh.descriptor`](contracts/payment/bitcoin-p2wpkh.descriptor) | bitcoin-p2wpkh | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:9989dbc0277aa56d0537dfa1635b72191ceb95e73d2f8d3b87bdb57396c3ae27` |
| [`contracts/payment/ergo-p2pk.descriptor`](contracts/payment/ergo-p2pk.descriptor) | ergo-p2pk | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:253f62743858b83f0a5bf1885d073205fa646fc5f0c9aacee5338e845dcf52e4` |
| [`contracts/reputation/ergo-reputation-proof.descriptor`](contracts/reputation/ergo-reputation-proof.descriptor) | ergo-reputation-proof, reputation proof | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:0bdf196fb7d27900b74e8cce57776efbb5e801669eb77c2b23f71dee2dc3b46f` |
| [`dependency_sources/service-file.descriptor`](dependency_sources/service-file.descriptor) | service-file, on_filesystem | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:4c12f8f4eceaa9be6d4b5c3b5568f354675dadaaa3527d4bb3781c6a152558b4` |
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
| [`environment_formats/any.descriptor`](environment_formats/any.descriptor) | any, text | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:a335ee4a50b1bd1519e0e9f7f67e726477a68d82b67f295619ac0d2dc165bcc9` |
| [`facts/architecture_resources/device-id.descriptor`](facts/architecture_resources/device-id.descriptor) | device-id | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:96d6bbecb206a0e3d93ce1f1de61b54120cb99c6e2114654dfe04b73d54761cb` |
| [`facts/architecture_resources/device-links.descriptor`](facts/architecture_resources/device-links.descriptor) | device-links, nvlink | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:513b7682d22bc4144bde5d64a9d7f3cf5fc5f6585b483e4a1a69b31d39e9ee2f` |
| [`facts/architecture_resources/device-place.descriptor`](facts/architecture_resources/device-place.descriptor) | device-place, location | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:21d371d048bade65ba373caeb0dd712009a1d16527451afb3f497f4f11f7f9d7` |
| [`facts/architecture_resources/pci-model.descriptor`](facts/architecture_resources/pci-model.descriptor) | pci-model, pci | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:413bfa29a50a530f63efa5bd2aaec8c2f26a12ff5315c8a75e31e1fc930bde39` |
| [`facts/architecture_resources/usb-model.descriptor`](facts/architecture_resources/usb-model.descriptor) | usb-model, usb | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:4e6bfc172a08825fc8dcf1512a95078ce7699e40f5172f8da508e0c96fb98bd0` |
| [`facts/start_receipt/device-models.descriptor`](facts/start_receipt/device-models.descriptor) | device-models | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:e380e7451b9dc962604c18c90174e0d19208134d440ede757f3399bc2cbb170d` |
| [`facts/start_receipt/guest-kernel.descriptor`](facts/start_receipt/guest-kernel.descriptor) | guest-kernel, kernel | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:31f52a237e8655cb6f97319bdf25950e58a129fe545660f238ed1bc865b7f4fe` |
| [`facts/uri/address-expiry.descriptor`](facts/uri/address-expiry.descriptor) | address-expiry, expiry | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:bef3f4f02e6ea3cb9f8d2fe05fc4b5f86091c2cdaad90421c333727c4b9deb7f` |
| [`fault_reasons/instance-hibernated-unannounced.descriptor`](fault_reasons/instance-hibernated-unannounced.descriptor) | instance-hibernated-unannounced, instance_hibernated_unannounced | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:29d5cf5d467de1f022ea1d1cf8e0b7e8cfa41127d8a414ce91525e546863e11a` |
| [`fault_reasons/instance-stopped-unannounced.descriptor`](fault_reasons/instance-stopped-unannounced.descriptor) | instance-stopped-unannounced, instance_stopped_unannounced | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:795561a2992c064a1e1e5c007ed543ca33a451dbce11e6920c57d2fcc4de4549` |
| [`fault_reasons/killed-with-mu.descriptor`](fault_reasons/killed-with-mu.descriptor) | killed-with-mu, killed_with_mu | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:3bfbacf3a500a03b91448817468d572e491f471541057133a1d1b5ef7fe4ff6d` |
| [`fault_reasons/maintenance-overcharged.descriptor`](fault_reasons/maintenance-overcharged.descriptor) | maintenance-overcharged, maintenance_overcharged | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:76a80c5d756bec83a89edb7d8217cd7c99e03e0fd90c1534dc9a281f53a4b0ed` |
| [`fault_reasons/maintenance-while-unreachable.descriptor`](fault_reasons/maintenance-while-unreachable.descriptor) | maintenance-while-unreachable, maintenance_while_unreachable | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:830aa059d9f5355ca6c5ee74817a6f58ec5682d21a121ceef7b00a8726b98662` |
| [`fault_reasons/statement-contradicts-receipt.descriptor`](fault_reasons/statement-contradicts-receipt.descriptor) | statement-contradicts-receipt, statement_contradicts_receipt | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:7e1cfdf0c829d7e5312c8eaf616f81b9e522367c6dfb3c3ad6df01a6715fd04d` |
| [`fault_reasons/statement-inconsistent.descriptor`](fault_reasons/statement-inconsistent.descriptor) | statement-inconsistent, statement_inconsistent | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:35d50b20083b4984eec002f357c9ef385728b07ad0a5e289403a70fb52289930` |
| [`fault_reasons/statement-overcharged.descriptor`](fault_reasons/statement-overcharged.descriptor) | statement-overcharged, statement_overcharged | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:0c45d932e838396bcb58db102a93c84bd84f4340bf2dc3d360dc37d90d1d39de` |
| [`ledgers/bitcoin-mainnet.descriptor`](ledgers/bitcoin-mainnet.descriptor) | bitcoin-mainnet | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:129958ea2cbc427100177980ea8f68ccc291d411201f5fd3507a059c42afc6c1` |
| [`ledgers/bitcoin-regtest.descriptor`](ledgers/bitcoin-regtest.descriptor) | bitcoin-regtest | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:b2d5cd692e5b404201c28be4dff2058824e57b87b0d5e57972638ad03ee70b07` |
| [`ledgers/bitcoin-signet.descriptor`](ledgers/bitcoin-signet.descriptor) | bitcoin-signet | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:6e044700e710f43416888debe01d0878d19eadf4a8ef87089aa9774da664d67c` |
| [`ledgers/bitcoin-testnet.descriptor`](ledgers/bitcoin-testnet.descriptor) | bitcoin-testnet | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:3275b974191a73d8d8f3d2976f26c60f78bcda9ad9e282b0deccaa43f65faafa` |
| [`ledgers/ergo-mainnet.descriptor`](ledgers/ergo-mainnet.descriptor) | ergo-mainnet | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:278da438bf361ebd4be5db03cec58d3c9e506a6e90eb7292cef523e96f61e603` |
| [`lexicons/bitcoin-core.descriptor`](lexicons/bitcoin-core.descriptor) | lexicon, bitcoin | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:22f364327d66a977259bfa19b9dfa9797626c61272f608524f32d51166bcf27d` |
| [`lexicons/celaut-core.descriptor`](lexicons/celaut-core.descriptor) | lexicon, celaut | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:fe2bd42223c8b43d4968dfe8d956e846d54ee3cb2214008bda4936da35137232` |
| [`lexicons/cpu-architecture.descriptor`](lexicons/cpu-architecture.descriptor) | lexicon, cpu | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:b2d91b54e930e83e4f4804093fd3d0398b6c172a7e3bc9c5d4c4278dbcced800` |
| [`lexicons/cryptography.descriptor`](lexicons/cryptography.descriptor) | lexicon, cryptography | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:35158f800ceebafadeeb7072a4d7f97afcd4979414af66f94ddd6473d48f9c7a` |
| [`lexicons/ergo-sigma.descriptor`](lexicons/ergo-sigma.descriptor) | lexicon, ergo, sigma | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:1456847930e6dd6cd0f2dd310d8c48e459cbaf1e46a5af63c57819737df390fe` |
| [`lexicons/ledger-terms.descriptor`](lexicons/ledger-terms.descriptor) | lexicon, ledger | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:7b25a612898837b2bf3983703149fb46dbf5667ee503909084a982f2df215451` |
| [`lexicons/linux-abi.descriptor`](lexicons/linux-abi.descriptor) | lexicon, linux, busybox | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:c2f57438d22b1e078c5b25a08b83d4fb9a345628ece9e40989864ecff138eb5c` |
| [`lexicons/protobuf-encoding.descriptor`](lexicons/protobuf-encoding.descriptor) | lexicon, protobuf | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:7b2bc7cd13721766c1ca524a71160e345b967247b5d7284c09473f81c76901fa` |
| [`lexicons/rpc-serialization.descriptor`](lexicons/rpc-serialization.descriptor) | lexicon, rpc, protobuf | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:186bb0008f9818e30ce289a0679c136ac6e9ba2384e41365916b2e9be6ad2a41` |
| [`lexicons/technical-english-core.descriptor`](lexicons/technical-english-core.descriptor) | lexicon | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:616c0173c2a43dc37ef814cbb0dc61dddb73fe1e3d036a58cb4bf3ff66ef26c0` |
| [`lexicons/text-notation.descriptor`](lexicons/text-notation.descriptor) | lexicon, notation | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:8f8c22f606cdc285ad8970ded70bc8aaac4ef51ab5db3ea9573f26f26f2ea3d7` |
| [`lexicons/web-formats.descriptor`](lexicons/web-formats.descriptor) | lexicon, web | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:9be097c42fcdd1b6d422297cc19bd432cf84d1c11ac461f19a1220ac8c6f41e0` |
| [`limits/calls.descriptor`](limits/calls.descriptor) | calls, rate limit | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:6185b280a5c644b25f4e86c2e3eaf924339173e1c4241dfce56ce6c669104dc8` |
| [`limits/chat-message-bytes.descriptor`](limits/chat-message-bytes.descriptor) | chat-message-bytes | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:4df7cf194c43e1cff7505759f14baf44eeea52d47d899c365f0691787974cc5f` |
| [`limits/chat-stored.descriptor`](limits/chat-stored.descriptor) | chat-stored | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:c0425100541ef17b43b51621a31726ecafbd4814b5980e5207b85490eeff4b37` |
| [`limits/descendant-accounts.descriptor`](limits/descendant-accounts.descriptor) | descendant-accounts | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:af0de7fd36b402a10575cb27318f1b945997cbf5a6b9b729bf905c704fa5912f` |
| [`limits/descendant-depth.descriptor`](limits/descendant-depth.descriptor) | descendant-depth | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:37011711bda2c1ea55ba31ec3f11341a7ca2a49eefce32d59540b5f39cf50c4d` |
| [`limits/hibernated-disk.descriptor`](limits/hibernated-disk.descriptor) | hibernated-disk | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:f446492ac7e962bfd7298152ad13f4b68304cb0ef982120d77c8308591dbef4f` |
| [`limits/hibernated-instances.descriptor`](limits/hibernated-instances.descriptor) | hibernated-instances | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:7e08a153056367adf46967f1b29f3386208bca6de03d93660d959afe17096307` |
| [`limits/network-bytes-per-day.descriptor`](limits/network-bytes-per-day.descriptor) | network-bytes-per-day | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:c4c0f9d624886986a216538ed338e3bb6c3868aa50c0469be7ead000c1ed8ca0` |
| [`limits/network-rate.descriptor`](limits/network-rate.descriptor) | network-rate | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:45883da9f37be2b8eb48c6390bee4e0024321b4acad16ac3f1836ff27f2680ab` |
| [`limits/recursion-hops.descriptor`](limits/recursion-hops.descriptor) | recursion-hops | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:a9968a7ad36c629407b5db136357f6ae40ef30eca23b2357d33f5131f3f84b28` |
| [`networks/all-addresses.descriptor`](networks/all-addresses.descriptor) | all-addresses, *, internet | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:48dfaf44e55f1d67b67fe03a8ae643405df9b4e5c975e85ce4b4988d13b15153` |
| [`networks/celaut-instances.descriptor`](networks/celaut-instances.descriptor) | celaut-instances | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:278882faef79a70db44d62940eae9f1f30556aa24b027053194229cf898f8291` |
| [`networks/host-name.descriptor`](networks/host-name.descriptor) | host-name, domain, dns | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:b767a620e31120d2bef351202cdcfa195d87403e39ca348c6d8945710de379c2` |
| [`networks/proof-of-work.descriptor`](networks/proof-of-work.descriptor) | proof-of-work, pow | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:580d72960bb2fc673dde9fc01ccd78c1f006f58890d7ed5969bd6d98e6ec34e1` |
| [`opinion_types/celaut-node-fault.descriptor`](opinion_types/celaut-node-fault.descriptor) | celaut-node-fault, fault report | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:4b0236454f16e6bce87ede31ed8f454d99cffb06e298d301e2260028af8b9fcb` |
| [`opinion_types/celaut-node-locator.descriptor`](opinion_types/celaut-node-locator.descriptor) | celaut-node-locator, locator, peer source | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:27e72bb826dc024746bbaad45ed4518293bf30f4b3643ea5ae4b9a6f10704190` |
| [`opinion_types/celaut-node.descriptor`](opinion_types/celaut-node.descriptor) | celaut-node, node | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:1aff8422bdcebcc5672609bfc672d05a6f00035940437715cdc91fb8bece1679` |
| [`opinion_types/descriptor-subset.descriptor`](opinion_types/descriptor-subset.descriptor) | descriptor-subset, subset | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:00b19ce09fcac8b6dbc7f9d7dbbe8e0c83df97e306612cfa2ae4f06f80d4e195` |
| [`opinion_types/descriptor-synonym.descriptor`](opinion_types/descriptor-synonym.descriptor) | descriptor-synonym, synonym | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:836d1bd6185eec016c9cc3ffdb2e7d503c1333bb99355a9a20f3a376af1b2197` |
| [`opinion_types/plain-text.descriptor`](opinion_types/plain-text.descriptor) | plain-text, text | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:6d94101c614f8da653b6e02f1efd8b481641647dd8d6608abbcfb18bf5f3b94a` |
| [`policies/api_slot/access.descriptor`](policies/api_slot/access.descriptor) | access | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:4385309f2d0d74a50fb0828798749616c3a9da69ff644e6812d03a6e52492c45` |
| [`policies/api_slot/tunnel_auth.descriptor`](policies/api_slot/tunnel_auth.descriptor) | tunnel_auth | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:79aadec0a7e0040cf7a91bef857e24591528643a4b5370aa9deb1f229dcddd07` |
| [`policies/api_slot/wake.descriptor`](policies/api_slot/wake.descriptor) | wake | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:0a55e24bdecd6577f0cde5bfe89ea10033da61a04446986e6c08b31438fd8b63` |
| [`policies/balance_statement_request/remaining-hops.descriptor`](policies/balance_statement_request/remaining-hops.descriptor) | remaining-hops, hops | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:a50cc3816e327bd198d443cd87ce01a5f0c0838597570d136566f348da45db17` |
| [`policies/configuration/device-selection.descriptor`](policies/configuration/device-selection.descriptor) | device-selection | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:ab5050034ffadc597120b47eb76400a8eb0e27f6a4d5adf6cd472203ae4880cd` |
| [`policies/configuration/instance-name.descriptor`](policies/configuration/instance-name.descriptor) | instance-name | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:b9a656818faf7bc17c01c6e5f8433d54c352ece814c7bb4b4cb1ee9e70a27ae5` |
| [`policies/container_init/config-file.descriptor`](policies/container_init/config-file.descriptor) | config-file, configuration file, __config__ | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:9ca14e5f8a476d10264950f491cab98644dd3f7b8219ea389c430da11d14eed6` |
| [`policies/container_init/guest-kernel.descriptor`](policies/container_init/guest-kernel.descriptor) | guest-kernel, kernel | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:ee48dd89af9af47d725ccd86efec5b66f017b224282ebad9e32c86baa9dc1a9f` |
| [`policies/container_init/notice.descriptor`](policies/container_init/notice.descriptor) | notice, stop notice, hibernate notice | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:935cdb04d9fec2ff1722e6475186d9e26f3507bd52058e24fa4fe2797622a839` |
| [`policies/device/attach.descriptor`](policies/device/attach.descriptor) | attach | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:1d7278552a79a32b54507dddd6490462a682034616b0aa54b3a7726a8204c5f4` |
| [`policies/device/bitstream.descriptor`](policies/device/bitstream.descriptor) | bitstream, fpga | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:172ff901398bb5938a1b702588b8197cad206d95a85ab5079de03c8aaa09ef0e` |
| [`policies/device/detach-notice.descriptor`](policies/device/detach-notice.descriptor) | detach-notice | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:35ebd0f5f95e12229e68dee559ebf28678a3f5720e8a32eb92693196e39660c5` |
| [`policies/device/link.descriptor`](policies/device/link.descriptor) | link | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:af7c665be610e887ab9b72f316f6db83e69467d25785ec390852ea243c1959f8` |
| [`policies/filesystem_entry/share.descriptor`](policies/filesystem_entry/share.descriptor) | share | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:06bc89491caed0c927611bb9fd54f835f1a6ae8886ce142f134512157629c0de` |
| [`policies/filesystem_root/entry_metadata.descriptor`](policies/filesystem_root/entry_metadata.descriptor) | entry_metadata | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:f283b59c3252aa46e5c05fe8a5ac5fd8d6b83e53bf2cc28442694078368343b5` |
| [`policies/filesystem_root/read_mode.descriptor`](policies/filesystem_root/read_mode.descriptor) | read_mode | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:44f8c597f1ef04c4a563ea713578029d99ce1ca5f40318839dc8154c90b2b36d` |
| [`policies/network/template.descriptor`](policies/network/template.descriptor) | template | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:090d66db766c6740b42370a5ee9bf2513d320b1fc1d3eb49d71560efc0789f17` |
| [`policies/recursion_guard/remaining-hops.descriptor`](policies/recursion_guard/remaining-hops.descriptor) | remaining-hops, hops | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:a50cc3816e327bd198d443cd87ce01a5f0c0838597570d136566f348da45db17` |
| [`policies/tunnel_request/receipts.descriptor`](policies/tunnel_request/receipts.descriptor) | receipts, tunnel receipts, checkpoints | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:834efd01806bc320870268098af45539f9e2d1a426cd6fd475e44b69c9117d82` |
| [`policies/tunnel_request/remaining-hops.descriptor`](policies/tunnel_request/remaining-hops.descriptor) | remaining-hops, hops | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:a50cc3816e327bd198d443cd87ce01a5f0c0838597570d136566f348da45db17` |
| [`prices/node/build.descriptor`](prices/node/build.descriptor) | build, build_mu | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:417a5ee71d397b37b04ba8b8f06082e32c4b0d0cfaa773413815771342fab511` |
| [`prices/node/cpu-time.descriptor`](prices/node/cpu-time.descriptor) | cpu-time, cpu_mu_per_vcpu_hour | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:ec8c0d66613fb9c71e43ba654ae6e582f8c41a496eceb03749968fc93bdfbda5` |
| [`prices/node/device-time.descriptor`](prices/node/device-time.descriptor) | device-time | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:4de78a61022f7cb31fa769004a0677770cc286d5c4c8fadb6c7ecf956a2ba034` |
| [`prices/node/disk-time.descriptor`](prices/node/disk-time.descriptor) | disk-time, disk_mu_per_gib_hour | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:88ea50e7e60ea23df6887a8cc29918ea2056539122b738ea1e4e8ff14a6d9a6b` |
| [`prices/node/kept-state.descriptor`](prices/node/kept-state.descriptor) | kept-state, hibernated disk | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:e6ff9d9395ff8c41ed813c2e272ee56002db14766f425b45e4f5739cb5e1682b` |
| [`prices/node/memory-time.descriptor`](prices/node/memory-time.descriptor) | memory-time, ram_mu_per_gib_hour | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:46fa14d5ae29f77f6c621f2a53a7dd5a32e04455a5f8fdda0526ce71f05356c9` |
| [`prices/node/modify-resources.descriptor`](prices/node/modify-resources.descriptor) | modify-resources, modify_resources_mu | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:4d4e074b379afdf13a2a7e81979670019fab669cad8f906c443a2e294332353b` |
| [`prices/node/network-bytes.descriptor`](prices/node/network-bytes.descriptor) | network-bytes, net_mu_per_gib | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:5cfbe6b7e9709fbfed9489a054e2772a492e10adacdc249078d8bfae0e873cb1` |
| [`prices/node/statement-query.descriptor`](prices/node/statement-query.descriptor) | statement-query, statement_query_mu | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:861368e728800e67aa6dfc3edb894d551ba0129fd1adad44346aa6aefa9843a8` |
| [`prices/node/statement-row.descriptor`](prices/node/statement-row.descriptor) | statement-row, statement_row_mu | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:16bd755b9013ed4251a20c0238936295cf68d1526314a68c0b8bd93d9557e039` |
| [`prices/node/tunnel-open.descriptor`](prices/node/tunnel-open.descriptor) | tunnel-open, tunnel_open_mu | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:78bdcdc1f4aebadc5e78a671404cb67c35718500283dac2ca6a716160c037002` |
| [`prices/service/call.descriptor`](prices/service/call.descriptor) | call, mu_per_call | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:dc14d13cb8dab6d160c8e412830dc714387739f2c5c08d46b56542611dc188d7` |
| [`prices/service/unlimited-hour.descriptor`](prices/service/unlimited-hour.descriptor) | unlimited-hour, mu_per_hour | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:98c1388dbcbd2547aabf7e91d19d0bf362dac9d32bd656bcb361e49c07f0cc89` |
| [`proof_of_work/blake2b-trailing-zeros.descriptor`](proof_of_work/blake2b-trailing-zeros.descriptor) | blake2b-trailing-zeros, blake2b | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:28560cc1ac6e2acb1659e3139aa6fb9d5a973e2459b30d68ca7f3c89d1415230` |
| [`proof_of_work/leading-zero-bits.descriptor`](proof_of_work/leading-zero-bits.descriptor) | leading-zero-bits | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:1922abb4d1014d69eefe0493f92a982615e6a4d7f685a7090dbca230b247d31b` |
| [`protocols/address/bee-rpc.descriptor`](protocols/address/bee-rpc.descriptor) | bee-rpc | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:de74a48b53a6aa08206203cf72032f1aecc814ed12cea73276709afc14402e94` |
| [`protocols/address/celaut-gateway.descriptor`](protocols/address/celaut-gateway.descriptor) | celaut-gateway | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:302bfa6b0de133adecb27292d9876705a0d14cbeaa333a675ca0fe43b51ae0f5` |
| [`protocols/address/ergo-p2p.descriptor`](protocols/address/ergo-p2p.descriptor) | ergo-p2p | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:41b497378008faad5f64c1ba34956019a6737e6e487110f89a0742646ac92f7e` |
| [`protocols/address/ergo-rest.descriptor`](protocols/address/ergo-rest.descriptor) | ergo-rest | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:8f348319bb88662a8f7c02ac99be3012afa976c3c2c72eb1290ba887f7664f6b` |
| [`protocols/address/grpc.descriptor`](protocols/address/grpc.descriptor) | grpc | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:cf3f6444bed082d42cf17b7957dae8de39958d2cf9f267ff33369ca5bf0afff9` |
| [`protocols/address/http2.descriptor`](protocols/address/http2.descriptor) | http2 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:b67009625aee1dd0d1a27ca95069070b5c81f76ebe48e0c64c8e859359b33131` |
| [`protocols/address/tcp.descriptor`](protocols/address/tcp.descriptor) | tcp | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:d73da6e47b3d890f42eef8b0ef2a017644230c80a01078259d881cd08b11210f` |
| [`protocols/address/tls.descriptor`](protocols/address/tls.descriptor) | tls | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:715e46bad20cddf62f842419e6726ea0ea0ef3f1a5e425545a6aa2baf9aeae8f` |
| [`protocols/address/tor-onion-v3.descriptor`](protocols/address/tor-onion-v3.descriptor) | tor-onion-v3 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:fdcf82b9fa2a679ef7b601a52fab4d91af923d154f4ba64de4a0cd541416890c` |
| [`protocols/address/udp.descriptor`](protocols/address/udp.descriptor) | udp | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:c7c9230d96377be0b8fe8acdd2501e2b0b20927057d77683ae448cb35b8acbd8` |
| [`quantities/benchmarks/float-ops.descriptor`](quantities/benchmarks/float-ops.descriptor) | float-ops, flt_ops_per_sec | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:6d2af78d2919145bb837c985eff82c1a36fc78c060a0060259b1965536962b3b` |
| [`quantities/benchmarks/int-ops.descriptor`](quantities/benchmarks/int-ops.descriptor) | int-ops, int_ops_per_sec | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:87e63ab4ac17b64072c953684e903f9e67b081021007621c7a19993a8bcfb2c0` |
| [`quantities/benchmarks/memory-bandwidth-1gib.descriptor`](quantities/benchmarks/memory-bandwidth-1gib.descriptor) | memory-bandwidth-1gib, mem_bandwidth_1gib_bytes_per_sec | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:b34a036f871ed3133ee95dba940c9a6b6377085e72986ee75e60838ab3e96816` |
| [`quantities/benchmarks/memory-bandwidth-256mib.descriptor`](quantities/benchmarks/memory-bandwidth-256mib.descriptor) | memory-bandwidth-256mib, mem_bandwidth_256mib_bytes_per_sec | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:3689df149a8737df039015de749ba5f76e5c87d0b2de34ce9c7662a53b6fb9c9` |
| [`quantities/benchmarks/memory-bandwidth-64mib.descriptor`](quantities/benchmarks/memory-bandwidth-64mib.descriptor) | memory-bandwidth-64mib, mem_bandwidth_64mib_bytes_per_sec | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:3f5caef1a019227023c12f66e1107b35b1671d1a4311ed820c606358b1fc86d3` |
| [`quantities/benchmarks/sha256-hashes.descriptor`](quantities/benchmarks/sha256-hashes.descriptor) | sha256-hashes, sha256_hashes_per_sec | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:96cb28862a100896e09022fcba058f9d6e1ad215cbdb7d0a724abfb0d1094d47` |
| [`quantities/resources/cpu.descriptor`](quantities/resources/cpu.descriptor) | cpu, vcpu, cores | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:397f454dcca9b0de52ca70c7f23213e7da348280f26210c663ef54579d0a5724` |
| [`quantities/resources/device-memory.descriptor`](quantities/resources/device-memory.descriptor) | device-memory, vram | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:414c2b643d72abcf837e808c4778b09b4b883f8e33cd5dc0d0421d7ea086a7e6` |
| [`quantities/resources/disk.descriptor`](quantities/resources/disk.descriptor) | disk, disk space, root filesystem | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:84770c35f3b22da6ded81343f0e033dcf1bc4fd0dbdaa1f41127a392639ae6a8` |
| [`quantities/resources/memory.descriptor`](quantities/resources/memory.descriptor) | memory, ram | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:011d71cb098813e2ff10dd1baf096f736bf2267b6d54670f6541394b5c293550` |
| [`schemas/celaut.Amount.descriptor`](schemas/celaut.Amount.descriptor) | celaut.Amount | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:a3e235e97ccfad8731ca89c9a969eee2eb6ca39ac1ade3095c9ecff137acdf51` |
| [`schemas/celaut.ArchitectureResources.descriptor`](schemas/celaut.ArchitectureResources.descriptor) | celaut.ArchitectureResources | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:cad129c5f271dc30bb9852fdb3607e3c0cbdd4fda154b8589eec52ef5ad0ae9e` |
| [`schemas/celaut.BalanceMovement.descriptor`](schemas/celaut.BalanceMovement.descriptor) | celaut.BalanceMovement | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:3c77766721fca9006aa1d49b04d0e29e3728f8fb89dea1b4a5457c0849e66d10` |
| [`schemas/celaut.BalanceStatement.descriptor`](schemas/celaut.BalanceStatement.descriptor) | celaut.BalanceStatement | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:f060dc7480b2c1331bffbe3ab655ef25a2ee91cbc2833a8f2fdd455b8cec1ce2` |
| [`schemas/celaut.BytesKeyValue.descriptor`](schemas/celaut.BytesKeyValue.descriptor) | celaut.BytesKeyValue | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:a1da59a0f7c7852939c218c2fd8aec6cea16ddf58997b71478153fa26906bff0` |
| [`schemas/celaut.Client.descriptor`](schemas/celaut.Client.descriptor) | celaut.Client | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:19409bca7e535648590d49e8b39cc502c9d283d4b9243749cc1af1511199b192` |
| [`schemas/celaut.Contract.descriptor`](schemas/celaut.Contract.descriptor) | celaut.Contract | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:6765ed699f532660561215a88dc79b7abed82417c9fa3d3cd2d6fbbf50cac837` |
| [`schemas/celaut.ContractRate.descriptor`](schemas/celaut.ContractRate.descriptor) | celaut.ContractRate | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:72fa3911084e79a63b6f5e5eccbc7e11fc85c4b980a889ae0c47230f6a55049c` |
| [`schemas/celaut.Descriptor.descriptor`](schemas/celaut.Descriptor.descriptor) | celaut.Descriptor | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:a20c3aac0c7d53e0c382f9c54db8721b75ffd518574bb9fd3a97eed47edb274a` |
| [`schemas/celaut.DescriptorKeyValue.descriptor`](schemas/celaut.DescriptorKeyValue.descriptor) | celaut.DescriptorKeyValue | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:44794608a7647e88229352ac09d63832d6cd1d7b3f5af93df3679b12fce50d13` |
| [`schemas/celaut.Device.descriptor`](schemas/celaut.Device.descriptor) | celaut.Device | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:0b96ee36474147056f4283c190325fa41db39a35f2ccdeccd607687a4182fbbf` |
| [`schemas/celaut.EstimatedCost.descriptor`](schemas/celaut.EstimatedCost.descriptor) | celaut.EstimatedCost | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:e764fba7b8ecf5a5beb96a3dce59e12d4d61df8afa07fff14ad6bf48fa75ac30` |
| [`schemas/celaut.EventChain.descriptor`](schemas/celaut.EventChain.descriptor) | celaut.EventChain | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:dd8927618c71cebc000070428943abd4d03d229f118ec8d8a5ec838970026ac2` |
| [`schemas/celaut.FormalPart.descriptor`](schemas/celaut.FormalPart.descriptor) | celaut.FormalPart | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:1ace60fc35883bdaf6c6934772d73adf262bf153bc078c201bbf16c4503e306b` |
| [`schemas/celaut.Hash.descriptor`](schemas/celaut.Hash.descriptor) | celaut.Hash | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:af732982602ca3976fbf69b426a0306c051ada499ade58c6933b72f57edc3cd8` |
| [`schemas/celaut.Layer.descriptor`](schemas/celaut.Layer.descriptor) | celaut.Layer | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:f50f56c27bc0851805efa8526ae2bad701b1777bbdc085ff7707950a84f9d019` |
| [`schemas/celaut.Limit.descriptor`](schemas/celaut.Limit.descriptor) | celaut.Limit | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:806fa5786061b5c41e0a6ab0e5f52ee8b359542263d4dda019ac38579340e7f2` |
| [`schemas/celaut.Peer.descriptor`](schemas/celaut.Peer.descriptor) | celaut.Peer | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:3bc0d272a6f57a495347fc032e2d3c4f18c2d4749e0cd79ab035bcab9a5f9c14` |
| [`schemas/celaut.Policy.descriptor`](schemas/celaut.Policy.descriptor) | celaut.Policy | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:e4ac065d403f0b4a964a03495fdc10cb4100175361035e54f39b52efb549b83e` |
| [`schemas/celaut.Quantity.descriptor`](schemas/celaut.Quantity.descriptor) | celaut.Quantity | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:d676b62fd060df818b2c2a85a3cbbce5a3446e032d5e001fe5cdedde621f7b0d` |
| [`schemas/celaut.Rate.descriptor`](schemas/celaut.Rate.descriptor) | celaut.Rate | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:d067885cc2bfa38405ae29caa70c7f5c97c8b18b111e8089b3cd5dea7114546a` |
| [`schemas/celaut.ReputationOpinion.descriptor`](schemas/celaut.ReputationOpinion.descriptor) | celaut.ReputationOpinion | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:2a760a01d9847cba34a1c8248bcd84b90063c9dcecdd2750d5bd349380b2423b` |
| [`schemas/celaut.ReputationProof.descriptor`](schemas/celaut.ReputationProof.descriptor) | celaut.ReputationProof | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:dc5a0bff1141c07220658ab84784168341c2e834684025f0eff1d245a42abf5c` |
| [`schemas/celaut.Service.Api.Slot.descriptor`](schemas/celaut.Service.Api.Slot.descriptor) | celaut.Service.Api.Slot | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:f6b43bc3f0e74e7caf5ca8a6d688597d8786c9f7e7a7c1369892d03d501641fc` |
| [`schemas/celaut.Service.Api.descriptor`](schemas/celaut.Service.Api.descriptor) | celaut.Service.Api | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:11fea3277e97f84cc82dbad9af8ea797acee15804b4f52ca4e277011495f3c1f` |
| [`schemas/celaut.Service.Container.Init.descriptor`](schemas/celaut.Service.Container.Init.descriptor) | celaut.Service.Container.Init | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:94d721cb45a5e6b8ec6dbbabbe045ab3b70fe4cd0b714c94b1a475e8c83530f0` |
| [`schemas/celaut.Service.Container.Resources.descriptor`](schemas/celaut.Service.Container.Resources.descriptor) | celaut.Service.Container.Resources | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:36f50f6ecd5aeedfbfb01858b50b4d56d9d072ef863e5a45bedf9190f3764362` |
| [`schemas/celaut.Service.Container.descriptor`](schemas/celaut.Service.Container.descriptor) | celaut.Service.Container | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:cfce96a4d0f1f5e9b4fa4657e34e1d5a2426c20ddf7b3be3a9afbb783ba08017` |
| [`schemas/celaut.Service.Network.descriptor`](schemas/celaut.Service.Network.descriptor) | celaut.Service.Network | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:cd13754240b0329861340b82102eec4a760ab909ab913297cba095371bb2a93a` |
| [`schemas/celaut.Service.descriptor`](schemas/celaut.Service.descriptor) | celaut.Service | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:e4ee0d2e138901698f5f94aa1ccc38be92e21d2037cc83e514b453610d5f8323` |
| [`schemas/celaut.Signed.descriptor`](schemas/celaut.Signed.descriptor) | celaut.Signed | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:26854fa1784e8d34e40a42d689b5917a253d290c1688f30fd479baf76ea6ef83` |
| [`schemas/celaut.StartReceipt.descriptor`](schemas/celaut.StartReceipt.descriptor) | celaut.StartReceipt | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:fb65e4cb9a47088af01e3ad3816f188ee7b25f50657526c03e7283184cc094c3` |
| [`schemas/celaut.TunnelCheckpoint.descriptor`](schemas/celaut.TunnelCheckpoint.descriptor) | celaut.TunnelCheckpoint | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:deb06716683faa7e4359b0061d3f7cd23ad062c3437180caa60fa88a07b85d5d` |
| [`schemas/celaut.Uri.descriptor`](schemas/celaut.Uri.descriptor) | celaut.Uri | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:bedf1020e8374ad75d93effbca886b9a35bb645d8c93bb4a90e4954e9f31c9f6` |
| [`schemas/celaut.chat.ChatEntry.descriptor`](schemas/celaut.chat.ChatEntry.descriptor) | celaut.chat.ChatEntry | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:04e49ed7ca04538da98dda56efbb05ad9d3a05bffd2bd6e496adea410b417bd2` |
| [`schemas/celaut.observe.ObserveCheckpoint.descriptor`](schemas/celaut.observe.ObserveCheckpoint.descriptor) | celaut.observe.ObserveCheckpoint | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:269f2bc0ce6bcdb942377c339e64c6bc7170e8e706e4384206604e0e62895bb6` |
| [`signatures/schemes/ed25519.descriptor`](signatures/schemes/ed25519.descriptor) | ed25519 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:6720e2084115bbc1049e1865b193ce1252e9a97c82f2a4ac1ca54c20604ab445` |
| [`terms/conditions/closed-growth.descriptor`](terms/conditions/closed-growth.descriptor) | closed-growth | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:9076b1915c45cb1d19523e20fc60d394dba7abfee10e05b74e6efad591e70c35` |
| [`terms/conditions/disk-over-at-most.descriptor`](terms/conditions/disk-over-at-most.descriptor) | disk-over-at-most | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:3c0da0bfc1f7b6338834639e37364943148b40e0045b72d8adc8f9073dcf4f93` |
| [`terms/conditions/hibernated-reclaim.descriptor`](terms/conditions/hibernated-reclaim.descriptor) | hibernated-reclaim | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:824f9302595e407115a3ba2f525ac4d4055c9d6d59bb2759227f304cf9e804f3` |
| [`terms/conditions/on-close.descriptor`](terms/conditions/on-close.descriptor) | on-close, on_close | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:67830d75ae4c58e3f24a64f648a0dd6682e0e491031db9da831a50833ee89ffc` |
| [`terms/conditions/scarcity-curve.descriptor`](terms/conditions/scarcity-curve.descriptor) | scarcity-curve, scarcity_curve | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:c1083f406df073ddfd7ae5928d1174b5de352b0956ed9140b13ef054a171e669` |
| [`terms/conditions/schedule.descriptor`](terms/conditions/schedule.descriptor) | schedule, activity window | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:d9d02894177d8aa5b25bba96d1b6bd2758563539c538684624c9f162af491125` |
| [`terms/promises/device-wipe.descriptor`](terms/promises/device-wipe.descriptor) | device-wipe | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:af098294012b99a6c84d5acfa0958e79e7e8f80c3c08407d5fa67125b6bd414a` |
| [`terms/promises/free-below-load.descriptor`](terms/promises/free-below-load.descriptor) | free-below-load, free_while_scarcity_below | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:fffc56b2ba65abc6964299ec1299b2a89d24897e802eb9a9c461964693d37572` |
| [`terms/promises/hibernated-grace.descriptor`](terms/promises/hibernated-grace.descriptor) | hibernated-grace, suspended_grace | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:824029aab7ff09011fae7b51a83ce4e9827f67bf25fdfd52c53b291b996bb038` |
| [`terms/promises/launch-load.descriptor`](terms/promises/launch-load.descriptor) | launch-load, launch_scarcity | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:edf0b2eb9730119c42b5f1326bb73ca8c747742c93e7b361b17db900986fb134` |
| [`terms/promises/new-client-credit.descriptor`](terms/promises/new-client-credit.descriptor) | new-client-credit, credit_mu_per_new_client | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:87f4e3d6b877472565dc3862a3630380426517e3241bd79056c2ce1a61d58905` |
| [`terms/promises/price-bound.descriptor`](terms/promises/price-bound.descriptor) | price-bound, price_bounded, price_volatility | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:141b0268181553d03b6d2e926ac55a33558fdedc17bb77a842c68facd97269c9` |
| [`terms/promises/scarcity-max.descriptor`](terms/promises/scarcity-max.descriptor) | scarcity-max, scarcity_max_multiplier | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:fbe10c96cbfd439f29b3e90ad70c53cf59bdddfab03a3ac74bc0b8d6ef1dfa44` |
| [`terms/promises/share-cost.descriptor`](terms/promises/share-cost.descriptor) | share-cost | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:c44453df239f48a7e8ee987555c18d4c837c16440e0349506f81babf42b4d6b1` |
| [`terms/promises/share-lifetime.descriptor`](terms/promises/share-lifetime.descriptor) | share-lifetime | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:2f467f3ec00322f4dede197ac964bf28261464566350898bd8c982c9eec0f8a7` |
| [`terms/promises/statement-retention.descriptor`](terms/promises/statement-retention.descriptor) | statement-retention, retention_days | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:95cbaa9a4ea7f4c3a76b7de5e20663c589206ec17ab8a0ec832bbccf3d9db63c` |
| [`terms/promises/stop-notice.descriptor`](terms/promises/stop-notice.descriptor) | stop-notice, stop_grace | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:3c211b5dd7a637ac3e307d7aff4799a4ecf2b0c8090170ff4b2d35bc126b4a4b` |
| [`terms/promises/wake-failure-grace.descriptor`](terms/promises/wake-failure-grace.descriptor) | wake-failure-grace, revive_failure_grace | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:27e4b853cff6834365f4d264f56b60235bd44325e7bc64a57f80895e60e917b2` |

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
