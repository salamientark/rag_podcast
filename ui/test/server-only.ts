// Stand-in for the `server-only` package in unit tests. The real one throws
// when it is loaded outside a server build, which is what Vitest is.
export {};
