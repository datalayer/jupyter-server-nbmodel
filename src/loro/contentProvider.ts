/*
 * Copyright (c) 2024-2025 Datalayer, Inc.
 *
 * Distributed under the terms of the Modified BSD License.
 */

import {
  jupyterServerRoom,
  LoroNotebookProvider,
  type LoroNotebookProviderOptions
} from '@datalayer/loro-sync/jupyter';
import { LoroNotebook, toPresenceUser } from '@datalayer/nbmodel/jupyter';
import type { ISharedDocument } from '@jupyter/ydoc';
import type {
  Contents,
  IContentProvider,
  ServerConnection,
  User
} from '@jupyterlab/services';
import { ISignal, Signal } from '@lumino/signaling';

/** The id the notebook widget factory names this provider by. */
export const LORO_CONTENT_PROVIDER_ID = 'loro';

/** A notebook opened on its Loro room. */
interface IOpenNotebook {
  path: string;
  notebook: LoroNotebook;
  /** Rejects when the room cannot be found or joined. */
  provider: Promise<LoroNotebookProvider>;
}

export interface ILoroContentProviderOptions {
  /** The drive the files are on: asked for a file's model, never its content. */
  drive: Pick<Contents.IDrive, 'get' | 'save' | 'fileChanged'>;
  serverSettings: ServerConnection.ISettings;
  /** Who the local user is, once the server said. */
  identity: () => Promise<User.IIdentity>;
  /** Makes the session request. JupyterLab's sends the cookie and the XSRF token. */
  makeRequest: (
    url: string,
    init: RequestInit,
    settings: ServerConnection.ISettings
  ) => Promise<Response>;
  /** Options of the rooms: presence throttle, reconnection delays, the WebSocket class. */
  join?: LoroNotebookProviderOptions['join'];
}

/**
 * Opens notebooks on their Loro room in place of the contents API: the
 * shared model is a `LoroNotebook`, its content comes over the room's
 * websocket, and the server saves the file.
 */
export class LoroContentProvider implements IContentProvider {
  constructor(options: ILoroContentProviderOptions) {
    this._options = options;
    options.drive.fileChanged.connect(this._onFileChanged, this);
    this.sharedModelFactory = {
      collaborative: true,
      createNew: (
        sharedOptions: Contents.ISharedFactoryOptions
      ): ISharedDocument | undefined => {
        if (sharedOptions.contentType !== 'notebook') {
          // Only notebooks have a Loro room: the others keep the contents API.
          return undefined;
        }
        return this._open(sharedOptions.path);
      }
    };
  }

  readonly sharedModelFactory: Contents.ISharedFactory;

  /** Tells a save made by the server, and a rename. */
  get fileChanged(): ISignal<IContentProvider, Contents.IChangedArgs> {
    return this._fileChanged;
  }

  /**
   * The provider of a notebook opened here, once it has joined its room;
   * `undefined` for a shared model that is not one of this provider's.
   */
  providerOf(notebook: unknown): Promise<LoroNotebookProvider> | undefined {
    for (const open of this._opened) {
      if (open.notebook === notebook) {
        return open.provider;
      }
    }
    return undefined;
  }

  /**
   * The file's model. For a notebook opened on its room the content is not
   * asked for: it is in the room, and the answer waits for the room to have
   * given it. A viewer's notebook is told not writable.
   */
  async get(
    localPath: string,
    options?: Contents.IFetchOptions
  ): Promise<Contents.IModel> {
    const open = this._find(localPath);
    if (!open) {
      return this._options.drive.get(localPath, {
        ...options,
        contentProviderId: undefined
      });
    }
    const [model, provider] = await Promise.all([
      this._options.drive.get(localPath, {
        ...options,
        content: false,
        contentProviderId: undefined
      }),
      open.provider.then(async provider => {
        await provider.ready;
        return provider;
      })
    ]);
    return {
      ...model,
      format: options?.format ?? 'json',
      writable: model.writable && !provider.readOnly
    };
  }

  /**
   * The server saves a room's notebook by itself, a moment after its last
   * change: saving a notebook open on its room answers the file's model.
   */
  async save(
    localPath: string,
    options: Partial<Contents.IModel> & Contents.IContentProvisionOptions = {}
  ): Promise<Contents.IModel> {
    if (!this._find(localPath)) {
      // A file that is not open on a room, as "Save As" writes one.
      return this._options.drive.save(localPath, {
        ...options,
        contentProviderId: undefined
      });
    }
    return this.get(localPath, {
      type: options.type,
      format: options.format,
      content: false
    });
  }

  dispose(): void {
    this._options.drive.fileChanged.disconnect(this._onFileChanged, this);
    for (const open of Array.from(this._opened)) {
      open.notebook.dispose();
    }
    Signal.clearData(this);
  }

  private _open(path: string): LoroNotebook {
    const { serverSettings, identity, makeRequest, join } = this._options;
    const notebook = new LoroNotebook();
    const open: IOpenNotebook = {
      path,
      notebook,
      provider: identity().then(user => {
        if (notebook.isDisposed) {
          throw new Error(`"${open.path}" was closed before its room opened.`);
        }
        return new LoroNotebookProvider({
          notebook,
          user: toPresenceUser(user),
          join,
          room: () =>
            jupyterServerRoom({
              baseUrl: serverSettings.baseUrl,
              wsUrl: serverSettings.wsUrl,
              // Where the file is now: it may have been renamed before a reconnection.
              path: open.path,
              token: serverSettings.token || undefined,
              fetch: (url, init) => makeRequest(url, init, serverSettings)
            })
        });
      })
    };
    // Told to whoever asks for the file; never an unhandled rejection.
    open.provider.catch(() => undefined);
    this._opened.add(open);
    notebook.disposed.connect(() => {
      this._opened.delete(open);
      void open.provider.then(
        provider => provider.dispose(),
        () => undefined
      );
    });
    return notebook;
  }

  private _find(localPath: string): IOpenNotebook | undefined {
    for (const open of this._opened) {
      if (open.path === localPath) {
        return open;
      }
    }
    return undefined;
  }

  private _onFileChanged(
    _sender: unknown,
    change: Contents.IChangedArgs
  ): void {
    if (change.type !== 'rename') {
      return;
    }
    const oldPath = change.oldValue?.path;
    const newPath = change.newValue?.path;
    if (!oldPath || !newPath) {
      return;
    }
    // The room is the file's, whatever its name: only the path is followed.
    for (const open of this._opened) {
      if (open.path === oldPath) {
        open.path = newPath;
      } else if (open.path.startsWith(`${oldPath}/`)) {
        open.path = `${newPath}${open.path.slice(oldPath.length)}`;
      }
    }
  }

  private readonly _options: ILoroContentProviderOptions;
  private readonly _opened = new Set<IOpenNotebook>();
  private readonly _fileChanged = new Signal<
    IContentProvider,
    Contents.IChangedArgs
  >(this);
}
