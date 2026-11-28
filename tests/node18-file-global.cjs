// Node 18 lacks two browser globals the communication web tests rely on
// (both became default globals in Node 20): the File class and WebCrypto.
// Load via:
//   node --require ./tests/node18-file-global.cjs --test tests/...
globalThis.File??=require('node:buffer').File;
globalThis.crypto??=require('node:crypto').webcrypto;
