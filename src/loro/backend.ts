/*
 * Copyright (c) 2024-2025 Datalayer, Inc.
 *
 * Distributed under the terms of the Modified BSD License.
 */

import { PageConfig } from '@jupyterlab/coreutils';

/** What the server keeps the notebooks' shared documents in. */
export type CollaborationBackend = 'loro' | 'yjs';

/** The page config option the server extension writes its backend to. */
export const BACKEND_OPTION = 'nbmodelCollaborationBackend';

/**
 * The backend the server runs with, as its page says. A page that does not
 * say comes from a server extension that does not match this frontend: that
 * is refused rather than guessed.
 */
export function collaborationBackend(): CollaborationBackend {
  const backend = PageConfig.getOption(BACKEND_OPTION);
  if (backend === 'loro' || backend === 'yjs') {
    return backend;
  }
  throw new Error(
    backend
      ? `jupyter-server-nbmodel: unknown collaboration backend "${backend}".`
      : 'jupyter-server-nbmodel: the server did not say its collaboration backend. ' +
        'The server extension and the JupyterLab extension must be the same version.'
  );
}
