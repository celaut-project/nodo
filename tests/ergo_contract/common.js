// Reads the descriptor of the protocol: the script (in the prose) and the ErgoTree (in the formal).
const fs = require('fs');
const { compile } = require('@fleet-sdk/compiler');

const text = fs.readFileSync(process.env.DESCRIPTOR || '/descriptor', 'utf8');
const START = 'The script (reputation_proof.es):\n\n';
const script = text.slice(text.indexOf(START) + START.length, text.indexOf('\n=== formal')).trimEnd() + '\n';
const publishedTree = (text.match(/^contract\.ergo_tree=(.*)$/m) || [])[1];
const tree = compile(script, { version: 1 });
module.exports = { script, publishedTree, tree };
