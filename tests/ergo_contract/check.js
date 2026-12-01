// The ErgoTree of the descriptor is the compilation of the script of its prose.
const { publishedTree, tree } = require('./common');
const hex = Buffer.from(tree.bytes).toString('hex');
console.log('compiled ErgoTree equals contract.ergo_tree:', hex === publishedTree);
process.exit(hex === publishedTree ? 0 : 1);
