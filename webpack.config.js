/*
 * Copyright (c) 2024-2025 Datalayer, Inc.
 *
 * Distributed under the terms of the Modified BSD License.
 */

/*
 * loro-crdt is WebAssembly: its bundler entry, which a development build
 * resolves, imports the `.wasm` file as a module, and its browser entry
 * awaits it at the top of the module.
 */
module.exports = {
  experiments: {
    asyncWebAssembly: true,
    topLevelAwait: true
  }
};
