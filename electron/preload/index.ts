import { contextBridge, ipcRenderer } from 'electron'

contextBridge.exposeInMainWorld('moseq', {
  openDirectory: (): Promise<string | null> =>
    ipcRenderer.invoke('dialog:openDirectory'),
  openFile: (title?: string): Promise<string | null> =>
    ipcRenderer.invoke('dialog:openFile', title),
  openPath: (path: string): Promise<string> =>
    ipcRenderer.invoke('shell:openPath', path),
  getBackendPort: (): Promise<number> =>
    ipcRenderer.invoke('backend:port')
})
