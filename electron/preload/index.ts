import { contextBridge, ipcRenderer } from 'electron'

contextBridge.exposeInMainWorld('moseq', {
  openDirectory: (): Promise<string | null> =>
    ipcRenderer.invoke('dialog:openDirectory'),
  openFile: (title?: string): Promise<string | null> =>
    ipcRenderer.invoke('dialog:openFile', title),
  getBackendPort: (): Promise<number> =>
    ipcRenderer.invoke('backend:port')
})
