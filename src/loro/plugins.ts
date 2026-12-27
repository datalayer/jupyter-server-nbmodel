/*
 * Copyright (c) 2024-2025 Datalayer, Inc.
 *
 * Distributed under the terms of the Modified BSD License.
 */

import type { LoroNotebookProvider } from '@datalayer/loro-sync/jupyter';
import {
  isLoroCell,
  loroBinding,
  loroCursors
} from '@datalayer/nbmodel/jupyter';
import {
  JupyterFrontEnd,
  JupyterFrontEndPlugin
} from '@jupyterlab/application';
import {
  EditorExtensionRegistry,
  IEditorExtensionRegistry,
  ybinding
} from '@jupyterlab/codemirror';
import {
  INotebookTracker,
  INotebookWidgetFactory,
  NotebookPanel,
  NotebookWidgetFactory
} from '@jupyterlab/notebook';
import { Contents, ServerConnection } from '@jupyterlab/services';
import { collaborationBackend } from './backend';
import {
  LORO_CONTENT_PROVIDER_ID,
  LoroContentProvider
} from './contentProvider';

/**
 * The plugins of the Yjs collaboration that open a notebook on a Yjs room
 * or read a cell's Yjs text: they cannot run beside the Loro backend.
 */
export const YJS_NOTEBOOK_PLUGINS = [
  '@jupyter/docprovider-extension:ynotebook',
  '@jupyter/collaboration-extension:userEditorCursors'
];

/** The editor extension JupyterLab binds an editor to its shared model with. */
export const SHARED_MODEL_BINDING = 'shared-model-binding';
export const LORO_REMOTE_CURSORS = 'loro-remote-cursors';

/**
 * The binding of an editor to its shared model: a Loro cell's text or a
 * Yjs text, by the model. It registers the name JupyterLab's own plugin
 * (`@jupyterlab/codemirror-extension:binding`, disabled by this extension)
 * registers, and does for a Yjs model exactly what that plugin does.
 */
export function registerSharedModelBinding(
  extensions: IEditorExtensionRegistry
): void {
  extensions.addExtension({
    name: SHARED_MODEL_BINDING,
    factory: options => {
      const sharedModel = options.model.sharedModel as any;
      return EditorExtensionRegistry.createImmutableExtension(
        isLoroCell(sharedModel)
          ? loroBinding(sharedModel)
          : ybinding({
              ytext: sharedModel.ysource,
              undoManager: sharedModel.undoManager ?? undefined
            })
      );
    }
  });
}

/** The others' carets and selections in the editor of a Loro cell. */
export function registerLoroCursors(
  extensions: IEditorExtensionRegistry
): void {
  extensions.addExtension({
    name: LORO_REMOTE_CURSORS,
    factory: options => {
      const sharedModel = options.model.sharedModel as any;
      return isLoroCell(sharedModel)
        ? EditorExtensionRegistry.createImmutableExtension(
            loroCursors(sharedModel)
          )
        : null;
    }
  });
}

/**
 * Take the Yjs notebook plugins out of the application. One that is already
 * activated cannot be taken back: it is named, for the caller to say.
 */
export function removeYjsNotebookPlugins(
  app: Pick<
    JupyterFrontEnd,
    'hasPlugin' | 'isPluginActivated' | 'deregisterPlugin'
  >
): string[] {
  const active: string[] = [];
  for (const id of YJS_NOTEBOOK_PLUGINS) {
    if (!app.hasPlugin(id)) {
      continue;
    }
    if (app.isPluginActivated(id)) {
      active.push(id);
    } else {
      app.deregisterPlugin(id);
    }
  }
  return active;
}

/**
 * Keep a notebook panel as its room allows: a viewer's notebook and its
 * cells are read-only, and become editable again if the access is raised.
 */
export function followAccess(
  panel: NotebookPanel,
  provider: Pick<LoroNotebookProvider, 'readOnly' | 'on'>
): void {
  const apply = (): void => {
    if (panel.isDisposed || !panel.content.model) {
      return;
    }
    const readOnly = provider.readOnly;
    panel.content.model.readOnly = readOnly;
    for (const cell of panel.content.widgets) {
      // A cell its metadata locks stays locked.
      cell.readOnly = readOnly || cell.model.getMetadata('editable') === false;
    }
  };
  const off = provider.on('readOnly', apply);
  const onCells = (): void => {
    if (provider.readOnly) {
      apply();
    }
  };
  panel.content.modelContentChanged.connect(onCells);
  panel.disposed.connect(() => {
    off();
    panel.content.modelContentChanged.disconnect(onCells);
  });
  apply();
}

export const sharedModelBinding: JupyterFrontEndPlugin<void> = {
  id: '@datalayer/jupyter-server-nbmodel:shared-model-binding',
  description:
    'Binds an editor to its shared model: a Loro cell or a Yjs text.',
  autoStart: true,
  requires: [IEditorExtensionRegistry],
  activate: (_app: JupyterFrontEnd, extensions: IEditorExtensionRegistry) => {
    registerSharedModelBinding(extensions);
    registerLoroCursors(extensions);
  }
};

export const loroNotebook: JupyterFrontEndPlugin<void> = {
  id: '@datalayer/jupyter-server-nbmodel:loro-notebook',
  description:
    'Opens notebooks on their Loro room when the server keeps them in Loro.',
  autoStart: true,
  requires: [INotebookWidgetFactory, INotebookTracker],
  activate: (
    app: JupyterFrontEnd,
    notebookFactory: NotebookWidgetFactory.IFactory,
    tracker: INotebookTracker
  ): void => {
    if (collaborationBackend() === 'yjs') {
      // The Yjs collaboration opens the notebooks.
      return;
    }
    const drive = (
      app.serviceManager.contents as Contents.IManager & {
        defaultDrive?: Contents.IDrive;
      }
    ).defaultDrive;
    const registry = drive?.contentProviderRegistry;
    if (!drive || !registry) {
      throw new Error(
        'jupyter-server-nbmodel: the default drive takes no content provider; ' +
          'the Loro backend needs JupyterLab 4.4 or later.'
      );
    }
    const users = app.serviceManager.user;
    const provider = new LoroContentProvider({
      drive,
      serverSettings: app.serviceManager.serverSettings,
      identity: async () => {
        await users.ready;
        if (!users.identity) {
          throw new Error(
            'jupyter-server-nbmodel: the server gave no identity.'
          );
        }
        return users.identity;
      },
      makeRequest: ServerConnection.makeRequest
    });
    registry.register(LORO_CONTENT_PROVIDER_ID, provider);

    const useLoro = (): void => {
      notebookFactory.contentProviderId = LORO_CONTENT_PROVIDER_ID;
    };
    useLoro();
    const active = removeYjsNotebookPlugins(app);
    // A Yjs plugin activated before this one named its own provider: the
    // factory is given this one again once every plugin has started.
    void app.started.then(useLoro);
    if (active.length > 0) {
      console.error(
        `[jupyter-server-nbmodel] The server keeps notebooks in Loro, and these Yjs plugins were already active: ${active.join(', ')}. ` +
          'Disable them (jupyter labextension disable <id>), or start the server with --Extension.collaboration_backend=yjs.'
      );
    }

    const follow = (panel: NotebookPanel): void => {
      const opening = provider.providerOf(panel.context.model.sharedModel);
      if (!opening) {
        return;
      }
      void opening.then(
        room => followAccess(panel, room),
        // The context shows why the notebook did not open.
        () => undefined
      );
    };
    tracker.widgetAdded.connect((_sender, panel) => follow(panel));
    tracker.forEach(follow);
    console.log(
      'JupyterLab extension jupyter-server-nbmodel opens notebooks on Loro.'
    );
  }
};
