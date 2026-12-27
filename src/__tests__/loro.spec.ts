/*
 * Copyright (c) 2024-2025 Datalayer, Inc.
 *
 * Distributed under the terms of the Modified BSD License.
 */

import { LoroNotebookProvider } from '@datalayer/loro-sync/jupyter';
import { isLoroCell, LoroNotebook } from '@datalayer/nbmodel/jupyter';
import { NotebookModel as LoroModel } from '@datalayer/nbmodel';
import { PageConfig } from '@jupyterlab/coreutils';
import { Signal } from '@lumino/signaling';
import { LoroDoc } from 'loro-crdt';
import { BACKEND_OPTION, collaborationBackend } from '../loro/backend';
import {
  LORO_CONTENT_PROVIDER_ID,
  LoroContentProvider
} from '../loro/contentProvider';
import {
  followAccess,
  LORO_REMOTE_CURSORS,
  loroNotebook,
  registerLoroCursors,
  registerSharedModelBinding,
  removeYjsNotebookPlugins,
  SHARED_MODEL_BINDING,
  sharedModelBinding,
  YJS_NOTEBOOK_PLUGINS
} from '../loro/plugins';

/*
 * The real modules pull in the whole JupyterLab UI, which Jest cannot load:
 * the tokens and the registry helpers are all these plugins take from them.
 */
jest.mock('@jupyterlab/notebook', () => ({
  INotebookTracker: { name: 'INotebookTracker' },
  INotebookWidgetFactory: { name: 'INotebookWidgetFactory' }
}));
jest.mock('@jupyterlab/codemirror', () => ({
  IEditorExtensionRegistry: { name: 'IEditorExtensionRegistry' },
  EditorExtensionRegistry: {
    createImmutableExtension: (extension: unknown) => ({ extension })
  },
  ybinding: (options: unknown) => ({ ybinding: options })
}));
jest.mock('@jupyterlab/services', () => ({
  ServerConnection: { makeRequest: jest.fn() }
}));

/*
 * The server's side of a room, without a network: the welcome, then the
 * snapshot and the version in answer to the sync request. Frames are one
 * type byte and a payload.
 */
const SYNC_REQUEST = 0x01;
const SYNC_SNAPSHOT = 0x02;
const SYNC_DONE = 0x04;
const WELCOME = 0x0a;

const frame = (
  type: number,
  payload: Uint8Array = new Uint8Array(0)
): Uint8Array => {
  const bytes = new Uint8Array(payload.length + 1);
  bytes[0] = type;
  bytes.set(payload, 1);
  return bytes;
};

const rooms = new Map<string, LoroDoc>();
const opened: string[] = [];

function roomDoc(id: string): LoroDoc {
  let doc = rooms.get(id);
  if (!doc) {
    doc = new LoroDoc();
    const model = LoroModel.fromJSON(doc, {
      cells: Array.from(
        { length: id === 'big' ? 1000 : 2 },
        (_unused, index) => ({
          id: `c${index}`,
          cell_type: 'code' as const,
          source: `x = ${index}`,
          metadata: {},
          outputs: [],
          execution_count: null
        })
      )
    });
    model.setState('document_id', id);
    model.dispose();
    doc.commit();
    rooms.set(id, doc);
  }
  return doc;
}

class RoomSocket {
  binaryType = 'arraybuffer';
  readyState = 0;
  onopen: (() => void) | null = null;
  onmessage: ((event: { data: unknown }) => void) | null = null;
  onclose: ((event: { code: number; reason: string }) => void) | null = null;
  onerror: (() => void) | null = null;
  sent = 0;
  private readonly doc: LoroDoc;
  private readonly access: string;

  constructor(url: string) {
    opened.push(url);
    const { pathname, searchParams } = new URL(url);
    this.doc = roomDoc(decodeURIComponent(pathname.split('/').pop()!));
    this.access = searchParams.get('token') === 'reader' ? 'view' : 'update';
    setTimeout(() => {
      this.readyState = 1;
      // The first frame of a connection, before any answer.
      this.answer(
        frame(
          WELCOME,
          new TextEncoder().encode(
            JSON.stringify({ access: this.access, kind: 'notebook' })
          )
        )
      );
      this.onopen?.();
    }, 0);
  }

  send(data: Uint8Array): void {
    this.sent++;
    if (data[0] === SYNC_REQUEST) {
      this.answer(frame(SYNC_SNAPSHOT, this.doc.export({ mode: 'snapshot' })));
      this.answer(frame(SYNC_DONE, this.doc.oplogVersion().encode()));
    }
  }

  close(code = 1000): void {
    this.readyState = 3;
    this.onclose?.({ code, reason: '' });
  }

  private answer(bytes: Uint8Array): void {
    setTimeout(() => this.onmessage?.({ data: bytes }), 0);
  }
}

const identity = {
  username: 'ada',
  name: 'Ada',
  display_name: 'Ada Lovelace',
  initials: 'AL',
  color: '#d1242f'
};

const until = async (condition: () => boolean, ms = 5000): Promise<void> => {
  const start = Date.now();
  while (!condition()) {
    if (Date.now() - start > ms) {
      throw new Error('timed out');
    }
    await new Promise(resolve => setTimeout(resolve, 5));
  }
};

function fakeDrive() {
  const drive = {
    fileChanged: undefined as any,
    get: jest.fn(async (path: string, options?: any) => ({
      name: path.split('/').pop(),
      path,
      type: 'notebook',
      writable: true,
      created: '',
      last_modified: '',
      mimetype: '',
      content: options?.content === false ? null : { cells: [] },
      format: options?.content === false ? null : 'json'
    })),
    save: jest.fn(async (path: string) => ({ path, saved: true }))
  };
  drive.fileChanged = new Signal<any, any>(drive);
  return drive;
}

describe('the collaboration backend of the page', () => {
  afterEach(() => {
    PageConfig.setOption(BACKEND_OPTION, '');
  });

  it('is what the server wrote', () => {
    PageConfig.setOption(BACKEND_OPTION, 'loro');
    expect(collaborationBackend()).toBe('loro');
    PageConfig.setOption(BACKEND_OPTION, 'yjs');
    expect(collaborationBackend()).toBe('yjs');
  });

  it('is refused when unknown or not said', () => {
    PageConfig.setOption(BACKEND_OPTION, 'automerge');
    expect(() => collaborationBackend()).toThrow(
      /unknown collaboration backend "automerge"/
    );
    PageConfig.setOption(BACKEND_OPTION, '');
    expect(() => collaborationBackend()).toThrow(
      /did not say its collaboration backend/
    );
  });
});

describe('the editor extensions', () => {
  const registry = () => {
    const added = new Map<string, any>();
    return {
      added,
      addExtension: (extension: { name: string; factory: any }) => {
        if (added.has(extension.name)) {
          throw new Error(
            `Extension named ${extension.name} is already registered.`
          );
        }
        added.set(extension.name, extension.factory);
      }
    };
  };

  it('bind a Loro cell with the Loro binding and a Yjs text with the Y binding', () => {
    const extensions = registry();
    registerSharedModelBinding(extensions as any);
    registerLoroCursors(extensions as any);
    expect(Array.from(extensions.added.keys())).toEqual([
      SHARED_MODEL_BINDING,
      LORO_REMOTE_CURSORS
    ]);
    const notebook = new LoroNotebook();
    notebook.insertCell(0, { cell_type: 'code', source: 'x = 1' });
    const cell = notebook.cells[0];
    expect(isLoroCell(cell)).toBe(true);
    const binding = extensions.added.get(SHARED_MODEL_BINDING);
    const cursors = extensions.added.get(LORO_REMOTE_CURSORS);

    const loro = binding({ model: { sharedModel: cell } });
    expect(loro.extension).toBeDefined();
    expect(loro.extension.ybinding).toBeUndefined();
    expect(cursors({ model: { sharedModel: cell } }).extension).toBeDefined();

    const ysource = { toString: () => 'x = 1' };
    const undoManager = {};
    const yjs = binding({ model: { sharedModel: { ysource, undoManager } } });
    expect(yjs.extension).toEqual({
      ybinding: { ytext: ysource, undoManager }
    });
    // No Loro caret on a Yjs cell.
    expect(cursors({ model: { sharedModel: { ysource } } })).toBeNull();
    notebook.dispose();
  });

  it('are registered by one plugin, whatever the backend', () => {
    const extensions = registry();
    void sharedModelBinding.activate({} as any, extensions as any);
    expect(extensions.added.size).toBe(2);
    expect(sharedModelBinding.autoStart).toBe(true);
  });

  it('the Yjs notebook plugins are taken out unless already active', () => {
    const deregistered: string[] = [];
    const app = {
      hasPlugin: (id: string) => id !== 'absent',
      isPluginActivated: (id: string) => id === YJS_NOTEBOOK_PLUGINS[1],
      deregisterPlugin: (id: string) => {
        deregistered.push(id);
      }
    };
    expect(removeYjsNotebookPlugins(app as any)).toEqual([
      YJS_NOTEBOOK_PLUGINS[1]
    ]);
    expect(deregistered).toEqual([YJS_NOTEBOOK_PLUGINS[0]]);
    expect(
      removeYjsNotebookPlugins({ ...app, hasPlugin: () => false } as any)
    ).toEqual([]);
  });
});

describe('the Loro content provider', () => {
  let sessions: Array<{ url: string; method: string }>;
  let providers: LoroContentProvider[];

  const contentProvider = (drive = fakeDrive(), token = '') => {
    const provider = new LoroContentProvider({
      drive: drive as any,
      serverSettings: {
        baseUrl: 'http://localhost:8888/',
        wsUrl: 'ws://localhost:8888/',
        token
      } as any,
      identity: async () => identity,
      join: { WebSocket: RoomSocket as any },
      makeRequest: async (url, init) => {
        sessions.push({ url, method: String(init.method) });
        if (url.endsWith('/missing.ipynb')) {
          return new Response('', { status: 404 });
        }
        const roomId = url.endsWith('/renamed.ipynb')
          ? 'file-1'
          : url.endsWith('/big.ipynb')
            ? 'big'
            : 'file-1';
        return new Response(
          JSON.stringify({
            roomId,
            fileId: roomId,
            format: 'json',
            type: 'notebook'
          })
        );
      }
    });
    providers.push(provider);
    return { provider, drive };
  };

  beforeEach(() => {
    sessions = [];
    providers = [];
    opened.length = 0;
  });

  afterEach(() => {
    providers.forEach(provider => provider.dispose());
  });

  it('opens a notebook on its room: the session, then the content over the websocket', async () => {
    const { provider, drive } = contentProvider();
    expect(provider.sharedModelFactory.collaborative).toBe(true);
    const shared = provider.sharedModelFactory.createNew({
      path: 'work/analysis.ipynb',
      format: 'json',
      contentType: 'notebook',
      collaborative: true
    }) as unknown as LoroNotebook;
    expect(shared).toBeInstanceOf(LoroNotebook);
    const model = await provider.get('work/analysis.ipynb', {
      type: 'notebook',
      format: 'json',
      content: true
    });
    // The file's model without its content, which the room gave.
    expect(drive.get).toHaveBeenCalledTimes(1);
    expect(drive.get.mock.calls[0][1]).toMatchObject({
      content: false,
      contentProviderId: undefined
    });
    expect(model).toMatchObject({
      path: 'work/analysis.ipynb',
      format: 'json',
      writable: true,
      content: null
    });
    expect(sessions).toEqual([
      {
        url: 'http://localhost:8888/api/loro/session/work/analysis.ipynb',
        method: 'PUT'
      }
    ]);
    // The room of the session, under the server's websocket URL.
    expect(opened).toEqual(['ws://localhost:8888/api/loro/ws/notebook/file-1']);
    expect(shared.cells.map(cell => cell.getSource())).toEqual([
      'x = 0',
      'x = 1'
    ]);
    // What the cell executor sends as `document_id`.
    expect(shared.getState('document_id')).toBe('file-1');
    const room = (await provider.providerOf(shared)) as LoroNotebookProvider;
    expect(room.synced).toBe(true);
    expect(room.room!.presence.getUser()).toMatchObject({
      id: 'ada',
      name: 'Ada Lovelace',
      color: '#d1242f'
    });

    // Saving sends nothing: the server saves the room.
    const saved = await provider.save('work/analysis.ipynb', {
      type: 'notebook',
      format: 'json',
      content: { cells: [] }
    });
    expect(saved).toMatchObject({ path: 'work/analysis.ipynb', content: null });
    expect(drive.save).not.toHaveBeenCalled();

    // Closing the notebook leaves the room.
    shared.dispose();
    await until(() => room.isDisposed);
    expect(provider.providerOf(shared)).toBeUndefined();
  });

  it('a viewer gets a notebook that is not writable', async () => {
    const { provider } = contentProvider(fakeDrive(), 'reader');
    const shared = provider.sharedModelFactory.createNew({
      path: 'analysis.ipynb',
      format: 'json',
      contentType: 'notebook'
    });
    const model = await provider.get('analysis.ipynb', {
      type: 'notebook',
      format: 'json'
    });
    expect(model.writable).toBe(false);
    expect((await provider.providerOf(shared))!.readOnly).toBe(true);
    // The server's token goes with the room.
    expect(opened).toEqual([
      'ws://localhost:8888/api/loro/ws/notebook/file-1?token=reader'
    ]);
  });

  it('a notebook the server has no room for fails to open', async () => {
    const { provider } = contentProvider();
    provider.sharedModelFactory.createNew({
      path: 'missing.ipynb',
      format: 'json',
      contentType: 'notebook'
    });
    await expect(
      provider.get('missing.ipynb', { type: 'notebook', format: 'json' })
    ).rejects.toThrow(/refused the Loro session of "missing.ipynb" \(404\)/);
  });

  it('other files keep the contents API', async () => {
    const { provider, drive } = contentProvider();
    expect(
      provider.sharedModelFactory.createNew({
        path: 'notes.md',
        format: 'text',
        contentType: 'file'
      })
    ).toBeUndefined();
    const model = await provider.get('notes.md', {
      type: 'file',
      format: 'text',
      content: true
    });
    expect(model.content).toEqual({ cells: [] });
    expect(drive.get.mock.calls[0][1]).toMatchObject({
      content: true,
      contentProviderId: undefined
    });
    await provider.save('copy.ipynb', {
      type: 'notebook',
      format: 'json',
      content: {}
    });
    expect(drive.save).toHaveBeenCalledTimes(1);
    expect(sessions).toEqual([]);
  });

  it('follows a rename', async () => {
    const { provider, drive } = contentProvider();
    provider.sharedModelFactory.createNew({
      path: 'old.ipynb',
      format: 'json',
      contentType: 'notebook'
    });
    await provider.get('old.ipynb', { type: 'notebook', format: 'json' });
    drive.fileChanged.emit({
      type: 'rename',
      oldValue: { path: 'old.ipynb' },
      newValue: { path: 'renamed.ipynb' }
    });
    drive.get.mockClear();
    await provider.get('renamed.ipynb', { type: 'notebook', format: 'json' });
    expect(drive.get.mock.calls[0][1]).toMatchObject({ content: false });
  });

  it('opens 1,000 cells with one session request and no traffic per cell', async () => {
    const { provider } = contentProvider();
    const start = performance.now();
    const shared = provider.sharedModelFactory.createNew({
      path: 'big.ipynb',
      format: 'json',
      contentType: 'notebook'
    }) as unknown as LoroNotebook;
    await provider.get('big.ipynb', { type: 'notebook', format: 'json' });
    const elapsed = performance.now() - start;
    const room = (await provider.providerOf(shared))!.room!;
    expect(shared.cells).toHaveLength(1000);
    expect(sessions).toHaveLength(1);
    // The sync request, the presence request and the presence: the same for any number of cells.
    expect(room.stats.framesSent).toBeLessThanOrEqual(4);
    expect(room.stats.snapshotsReceived).toBe(1);
    console.log(
      `[bench] content provider: 1000 cells open in ${elapsed.toFixed(1)} ms (${room.stats.framesSent} frames sent, ${room.stats.framesReceived} received)`
    );
    expect(elapsed).toBeLessThan(3000);
  });
});

describe('the Loro notebook plugin', () => {
  const application = (overrides: Record<string, unknown> = {}) => {
    const registered = new Map<string, unknown>();
    const drive = {
      ...fakeDrive(),
      contentProviderRegistry: {
        register: (id: string, p: unknown) => registered.set(id, p)
      }
    };
    let started: () => void = () => undefined;
    const app = {
      serviceManager: {
        contents: { defaultDrive: drive },
        serverSettings: {
          baseUrl: 'http://localhost:8888/',
          wsUrl: 'ws://localhost:8888/',
          token: ''
        },
        user: { ready: Promise.resolve(), identity }
      },
      hasPlugin: () => false,
      isPluginActivated: () => false,
      deregisterPlugin: jest.fn(),
      started: new Promise<void>(resolve => {
        started = resolve;
      }),
      ...overrides
    };
    const tracker = {
      widgetAdded: new Signal<any, any>({}),
      forEach: jest.fn()
    };
    const factory: { contentProviderId?: string } = {};
    return { app, registered, tracker, factory, start: () => started() };
  };

  afterEach(() => {
    PageConfig.setOption(BACKEND_OPTION, '');
  });

  it('steps aside when the server keeps notebooks in Yjs', () => {
    PageConfig.setOption(BACKEND_OPTION, 'yjs');
    const { app, registered, tracker, factory } = application();
    void loroNotebook.activate(app as any, factory, tracker);
    expect(registered.size).toBe(0);
    expect(factory.contentProviderId).toBeUndefined();
    expect(tracker.forEach).not.toHaveBeenCalled();
  });

  it('with Loro: registers its content provider and gives it to the notebook factory, again after the others started', async () => {
    PageConfig.setOption(BACKEND_OPTION, 'loro');
    const error = jest
      .spyOn(console, 'error')
      .mockImplementation(() => undefined);
    const log = jest.spyOn(console, 'log').mockImplementation(() => undefined);
    const { app, registered, tracker, factory, start } = application({
      hasPlugin: (id: string) => YJS_NOTEBOOK_PLUGINS.includes(id),
      isPluginActivated: (id: string) => id === YJS_NOTEBOOK_PLUGINS[0]
    });
    void loroNotebook.activate(app as any, factory, tracker);
    expect(registered.get(LORO_CONTENT_PROVIDER_ID)).toBeInstanceOf(
      LoroContentProvider
    );
    expect(factory.contentProviderId).toBe('loro');
    // The Yjs plugin that was not active is gone; the active one is named.
    expect(app.deregisterPlugin).toHaveBeenCalledWith(YJS_NOTEBOOK_PLUGINS[1]);
    expect(error).toHaveBeenCalledTimes(1);
    expect(error.mock.calls[0][0]).toContain(YJS_NOTEBOOK_PLUGINS[0]);
    // What the Yjs plugin does when it activates later.
    factory.contentProviderId = 'rtc';
    start();
    await Promise.resolve();
    await Promise.resolve();
    expect(factory.contentProviderId).toBe('loro');
    error.mockRestore();
    log.mockRestore();
  });

  it('refuses a backend it does not know', () => {
    PageConfig.setOption(BACKEND_OPTION, 'other');
    const { app, tracker, factory } = application();
    expect(() => loroNotebook.activate(app as any, factory, tracker)).toThrow(
      /unknown collaboration backend/
    );
  });

  it('a viewer’s panel is read-only, and editable again when the access is raised', () => {
    let readOnly = true;
    const listeners = new Set<() => void>();
    const room = {
      get readOnly() {
        return readOnly;
      },
      on: (_event: string, listener: () => void) => {
        listeners.add(listener);
        return () => listeners.delete(listener);
      }
    };
    const cell = (editable?: boolean) => ({
      readOnly: false,
      model: { getMetadata: () => editable }
    });
    const widgets = [cell(), cell(false)];
    const content = {
      model: { readOnly: false },
      widgets,
      modelContentChanged: new Signal<any, void>({})
    };
    const panel = {
      isDisposed: false,
      content,
      disposed: new Signal<any, void>({})
    };
    followAccess(panel as any, room as any);
    expect(content.model.readOnly).toBe(true);
    expect(widgets.map(widget => widget.readOnly)).toEqual([true, true]);
    // A cell added later is read-only too.
    widgets.push(cell());
    content.modelContentChanged.emit();
    expect(widgets[2].readOnly).toBe(true);
    readOnly = false;
    listeners.forEach(listener => listener());
    expect(content.model.readOnly).toBe(false);
    // The cell its metadata locks stays locked.
    expect(widgets.map(widget => widget.readOnly)).toEqual([
      false,
      true,
      false
    ]);
    panel.disposed.emit();
    expect(listeners.size).toBe(0);
  });
});
