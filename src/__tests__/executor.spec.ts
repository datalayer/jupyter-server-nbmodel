/*
 * Copyright (c) 2024-2025 Datalayer, Inc.
 *
 * Distributed under the terms of the Modified BSD License.
 */

import type { CodeCell } from '@jupyterlab/cells';
import { KernelError } from '@jupyterlab/notebook';
import { NotebookCellServerExecutor } from '../executor';
import { requestServer } from '../requestServer';

/*
 * The real modules pull in the whole JupyterLab UI, which Jest cannot load
 * (ESM-only dependencies). `KernelError` is stubbed with the shape of the one
 * of `@jupyterlab/notebook`.
 */
jest.mock('@jupyterlab/apputils', () => ({
  Dialog: { okButton: jest.fn() },
  showDialog: jest.fn()
}));
jest.mock('@jupyterlab/notebook', () => ({
  KernelError: class KernelError extends Error {
    readonly errorName: string;
    readonly errorValue: string;
    readonly traceback: string[];
    constructor(content: any) {
      super(`KernelReplyNotOK: ${content.ename} ${content.evalue}`);
      this.errorName = content.ename;
      this.errorValue = content.evalue;
      this.traceback = content.traceback;
    }
  }
}));
jest.mock('../requestServer', () => ({ requestServer: jest.fn() }));

const errorOutput = {
  output_type: 'error',
  ename: 'ZeroDivisionError',
  evalue: 'division by zero',
  traceback: ['Traceback (most recent call last)', 'ZeroDivisionError']
};

function createRun(source: string) {
  const sharedModel = {
    getSource: () => source,
    getId: () => 'cell-id',
    getOutputs: () => [] as any[],
    execution_count: null as number | null,
    executionState: 'idle',
    changed: { connect: jest.fn(), disconnect: jest.fn() },
    transact: jest.fn((fn: () => void) => fn())
  };
  const clearExecution = jest.fn();
  const cell = {
    isDisposed: false,
    model: {
      type: 'code',
      trusted: false,
      sharedModel,
      clearExecution,
      getMetadata: jest.fn(),
      deleteMetadata: jest.fn()
    },
    outputArea: { model: { clear: jest.fn(), add: jest.fn() } }
  } as unknown as CodeCell;
  const onCellExecuted = jest.fn();
  const options: any = {
    cell,
    notebook: { sharedModel: { getState: () => 'doc-id' } },
    notebookConfig: { recordTiming: false },
    onCellExecuted,
    onCellExecutionScheduled: jest.fn(),
    sessionContext: {
      isTerminating: false,
      pendingInput: false,
      hasNoKernel: false,
      session: {
        path: 'nb.ipynb',
        kernel: { id: 'kernel-id', serverSettings: undefined }
      }
    }
  };
  const executor = new NotebookCellServerExecutor({
    serverSettings: { baseUrl: 'http://localhost/' } as any
  });
  return { executor, options, onCellExecuted, clearExecution };
}

function answer(data: object): void {
  (requestServer as jest.Mock).mockResolvedValue({
    status: 200,
    json: async () => data
  });
}

describe('NotebookCellServerExecutor.runCell', () => {
  beforeEach(() => {
    (requestServer as jest.Mock).mockReset();
  });

  it('signals the kernel error of a failed execution', async () => {
    answer({
      status: 'error',
      execution_count: null,
      outputs: JSON.stringify([errorOutput])
    });
    const { executor, options, onCellExecuted } = createRun('1/0');

    await expect(executor.runCell(options)).resolves.toBe(true);

    expect(onCellExecuted).toHaveBeenCalledTimes(1);
    const args = onCellExecuted.mock.calls[0][0];
    expect(args.success).toBe(false);
    expect(args.error).toBeInstanceOf(KernelError);
    expect(args.error.errorName).toBe('ZeroDivisionError');
    expect(args.error.errorValue).toBe('division by zero');
    expect(args.error.traceback).toEqual(errorOutput.traceback);
  });

  it('signals no error for a successful execution', async () => {
    answer({ status: 'ok', execution_count: null, outputs: '[]' });
    const { executor, options, onCellExecuted } = createRun('1');

    await executor.runCell(options);

    expect(onCellExecuted).toHaveBeenCalledWith(
      expect.objectContaining({ success: true })
    );
    expect(onCellExecuted.mock.calls[0][0].error).toBeUndefined();
  });

  it('signals the caught error when the request fails', async () => {
    const failure = new Error('network down');
    (requestServer as jest.Mock).mockRejectedValue(failure);
    const { executor, options, onCellExecuted } = createRun('1');

    await expect(executor.runCell(options)).rejects.toBe(failure);

    expect(onCellExecuted).toHaveBeenCalledWith({
      cell: options.cell,
      success: false,
      error: failure
    });
  });

  it.each(['', '   ', '\n\t \n'])(
    'does not submit the empty cell %j to the server',
    async source => {
      const { executor, options, onCellExecuted, clearExecution } =
        createRun(source);

      await expect(executor.runCell(options)).resolves.toBe(true);

      expect(requestServer).not.toHaveBeenCalled();
      expect(clearExecution).toHaveBeenCalledTimes(1);
      expect(onCellExecuted).toHaveBeenCalledTimes(1);
      expect(onCellExecuted).toHaveBeenCalledWith({
        cell: options.cell,
        success: true
      });
    }
  );

  it('trusts the executed cell, and only it, before submitting it', async () => {
    const { executor, options } = createRun('1');
    const { cell } = options;
    const otherCell = createRun('2').options.cell;
    options.notebook.cells = [cell, otherCell].map(({ model }) => model);
    let trustedOnRequest = false;
    (requestServer as jest.Mock).mockImplementation(async () => {
      trustedOnRequest = cell.model.trusted;
      return {
        status: 200,
        json: async () => ({ status: 'ok', execution_count: 1, outputs: '[]' })
      };
    });

    await executor.runCell(options);

    expect(trustedOnRequest).toBe(true);
    expect(otherCell.model.trusted).toBe(false);
  });

  it('still submits a cell with code', async () => {
    answer({ status: 'ok', execution_count: null, outputs: '[]' });
    const { executor, options, onCellExecuted } = createRun('1');

    await expect(executor.runCell(options)).resolves.toBe(true);

    expect(requestServer).toHaveBeenCalledTimes(1);
    expect(onCellExecuted).toHaveBeenCalledWith(
      expect.objectContaining({ success: true })
    );
  });
});
