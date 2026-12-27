const jestJupyterLab = require('@jupyterlab/testutils/lib/jest-config');

const esModules = [
  '@codemirror',
  '@datalayer/loro-sync',
  '@datalayer/nbmodel',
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
 * In a checkout that has loro-sync or nbmodel beside it, not built or not
 * installed, their entry points are read, and type-checked, from their
 * sources.
 */
const fs = require('fs');
const path = require('path');

function isInstalled(name) {
  try {
    require.resolve(`${name}/package.json`, { paths: [__dirname] });
    return true;
  } catch (error) {
    return false;
  }
}

const loroSync = path.resolve(__dirname, '../../loro/sync');
const loroSyncFromSources =
  fs.existsSync(path.join(loroSync, 'src/index.ts')) &&
  !fs.existsSync(path.join(loroSync, 'lib/index.js'));

const nbmodel = path.resolve(__dirname, '../nbmodel');
const nbmodelFromSources =
  fs.existsSync(path.join(nbmodel, 'src/index.ts')) &&
  (!isInstalled('@datalayer/nbmodel') ||
    !fs.existsSync(path.join(nbmodel, 'lib/index.js')));

const siblingSources = {};
const siblingPaths = {};
if (loroSyncFromSources) {
  siblingSources['^@datalayer/loro-sync$'] = `${loroSync}/src/index.ts`;
  siblingSources['^@datalayer/loro-sync/(server|jupyter)$'] =
    `${loroSync}/src/$1/index.ts`;
  siblingPaths['@datalayer/loro-sync'] = [`${loroSync}/src/index.ts`];
  siblingPaths['@datalayer/loro-sync/*'] = [`${loroSync}/src/*/index.ts`];
}
if (nbmodelFromSources) {
  siblingSources['^@datalayer/nbmodel$'] = `${nbmodel}/src/index.ts`;
  siblingSources['^@datalayer/nbmodel/(jupyter)$'] =
    `${nbmodel}/src/$1/index.ts`;
  siblingPaths['@datalayer/nbmodel'] = [`${nbmodel}/src/index.ts`];
  siblingPaths['@datalayer/nbmodel/*'] = [`${nbmodel}/src/*/index.ts`];
}
const transform = { ...baseConfig.transform };
if (loroSyncFromSources || nbmodelFromSources) {
  const { compilerOptions } = require('./tsconfig.json');
  const { composite, declaration, incremental, outDir, rootDir, ...options } =
    compilerOptions;
  transform['^.+\\.tsx?$'] = [
    'ts-jest/legacy',
    {
      tsconfig: {
        ...options,
        types: ['jest', 'node'],
        noEmitOnError: false,
        paths: siblingPaths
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
    ...siblingSources,
    // The browser build of loro-crdt is an ES module that loads its wasm.
    '^loro-crdt$': require.resolve('loro-crdt/nodejs/index.js')
  },
  transform,
  testRegex: 'src/.*/.*.spec.ts[x]?$',
  transformIgnorePatterns: [`/node_modules/(?!${esModules}).+`]
};
