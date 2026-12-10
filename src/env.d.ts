interface Window {
  moseq: {
    openDirectory: () => Promise<string | null>
    openFile: (title?: string) => Promise<string | null>
    openPath: (path: string) => Promise<string>
    getBackendPort: () => Promise<number>
  }
}
