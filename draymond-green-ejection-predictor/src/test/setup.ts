import '@testing-library/jest-dom/vitest';

// Recharts measures its container, which jsdom always reports as 0x0.
class ResizeObserverStub {
  observe() {}
  unobserve() {}
  disconnect() {}
}
globalThis.ResizeObserver ??= ResizeObserverStub as unknown as typeof ResizeObserver;
