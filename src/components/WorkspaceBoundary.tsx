import { Component, type ReactNode } from "react";
import { navigate, useLocation } from "../lib/router";

class PageBoundary extends Component<{ children: ReactNode; resetKey: string }, { failed: boolean; resetKey: string }> {
  state = { failed: false, resetKey: this.props.resetKey };
  static getDerivedStateFromError() { return { failed: true }; }
  static getDerivedStateFromProps(props: { resetKey: string }, state: { resetKey: string }) {
    return props.resetKey === state.resetKey ? null : { failed: false, resetKey: props.resetKey };
  }
  render() {
    if (!this.state.failed) return this.props.children;
    return <main role="alert" className="grid min-h-screen place-items-center bg-page p-6 text-ink">
      <div className="max-w-lg space-y-4"><h1 className="text-xl font-semibold">This page could not be displayed</h1>
        <p className="text-sm text-ink-2">Reload the workspace or return to the overview to continue. No exception details or record content are shown here.</p>
        <div className="flex gap-3"><button type="button" className="rounded border border-line px-3 py-2 text-sm" onClick={() => window.location.reload()}>Reload workspace</button>
          <button type="button" className="rounded border border-line px-3 py-2 text-sm" onClick={() => { navigate("/"); this.setState({ failed: false }); }}>Return to overview</button></div>
      </div>
    </main>;
  }
}

export default function WorkspaceBoundary({ children }: { children: ReactNode }) {
  const { path } = useLocation();
  return <PageBoundary resetKey={path}>{children}</PageBoundary>;
}
