const jestJupyterLab = require('@jupyterlab/testutils/lib/jest-config');

const esModules = [
  '@codemirror',
  '@jupyter/ydoc',
  '@jupyterlab/',
  'lib0',
  'nanoid',
  'vscode-ws-jsonrpc',
  'y-protocols',
  'y-websocket',
  'yjs'
].join('|');

const baseConfig = jestJupyterLab(__dirname);

/*
 * In a checkout that has loro-sync beside it and not built, its subpaths are
 * read, and type-checked, from their sources.
 */
const fs = require('fs');
const path = require('path');
const loroSync = path.resolve(__dirname, '../../loro/sync');
const fromSources =
  fs.existsSync(path.join(loroSync, 'src/jupyter/index.ts')) &&
  !fs.existsSync(path.join(loroSync, 'lib/jupyter/index.js'));
const loroSyncSources = fromSources
  ? {
      '^@datalayer/loro-sync/(jupyter|server|notebook)$': `${loroSync}/src/$1/index.ts`
    }
  : {};
const transform = { ...baseConfig.transform };
if (fromSources) {
  const { compilerOptions } = require('./tsconfig.json');
  const {
    composite,
    declaration,
    incremental,
    outDir,
    rootDir,
    ...options
  } = compilerOptions;
  transform['^.+\\.tsx?$'] = [
    'ts-jest/legacy',
    {
      tsconfig: {
        ...options,
        types: ['jest', 'node'],
        noEmitOnError: false,
        paths: { '@datalayer/loro-sync/*': [`${loroSync}/src/*/index.ts`] }
      }
    }
  ];
}

module.exports = {
  ...baseConfig,
  automock: false,
  collectCoverageFrom: [
    'src/**/*.{ts,tsx}',
    '!src/**/*.d.ts',
    '!src/**/.ipynb_checkpoints/*'
  ],
  coverageReporters: ['lcov', 'text'],
  moduleNameMapper: {
    ...baseConfig.moduleNameMapper,
    ...loroSyncSources,
    // The browser build of loro-crdt is an ES module that loads its wasm.
    '^loro-crdt$': require.resolve('loro-crdt/nodejs/index.js')
  },
  transform,
  testRegex: 'src/.*/.*.spec.ts[x]?$',
  transformIgnorePatterns: [`/node_modules/(?!${esModules}).+`]
};
