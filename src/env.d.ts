interface Window {
  moseq: {
    openDirectory: () => Promise<string | null>
    openFile: (title?: string) => Promise<string | null>
    getBackendPort: () => Promise<number>
  }
}
