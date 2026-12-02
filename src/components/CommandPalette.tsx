import { useRef, useState } from "react";
import { ArrowUpRight, Search } from "lucide-react";
import { NAV_ITEMS } from "../navigation";
import { navigate } from "../lib/router";
import { Dialog, EmptyState, TextInput } from "./ui";

export default function CommandPalette({ onClose }: { onClose: () => void }) {
  const [query, setQuery] = useState("");
  const results = useRef<HTMLDivElement>(null);
  const terms = query.toLocaleLowerCase().trim().split(/\s+/).filter(Boolean);
  const relevance = (label: string) => {
    const title = label.toLocaleLowerCase(), text = query.trim().toLocaleLowerCase();
    return title === text ? 100 : title.startsWith(text) ? 50 : terms.every((term) => title.includes(term)) ? 20 : 0;
  };
  const matches = NAV_ITEMS.filter((item) => terms.every((term) => `${item.label} ${item.summary}`.toLocaleLowerCase().includes(term)))
    .sort((first, second) => relevance(second.label) - relevance(first.label));
  const open = (path: string) => { onClose(); navigate(path); };
  return <Dialog title="Find a workspace" description="Search pages and tools. Use Tab to move through results, Enter to open, or Escape to close." onClose={onClose}>
    <div className="relative">
      <Search aria-hidden size={16} className="pointer-events-none absolute left-3 top-3 text-ink-3" />
      <TextInput data-autofocus aria-label="Search workspace pages" placeholder="Try documents, anatomy, models…" className="pl-9" value={query}
        onChange={(event) => setQuery(event.target.value)} onKeyDown={(event) => {
          if (event.key === "ArrowDown") { event.preventDefault(); results.current?.querySelector<HTMLButtonElement>("button")?.focus(); }
          if (event.key === "Enter" && matches.length > 0) { event.preventDefault(); open(matches[0].path); }
        }} />
    </div>
    <p className="my-3 text-xs text-ink-3" role="status">{matches.length} {matches.length === 1 ? "destination" : "destinations"}</p>
    <div ref={results} className="max-h-[50vh] space-y-1 overflow-y-auto" aria-label="Workspace search results">
      {matches.map((item) => <button key={item.path} type="button" onClick={() => open(item.path)} className="group flex w-full items-center gap-3 rounded-xl border border-transparent p-3 text-left transition-colors hover:border-line hover:bg-surface-2 focus-visible:bg-accent-soft">
        <span className="grid h-9 w-9 shrink-0 place-items-center rounded-lg border border-line bg-surface-2 text-accent-text"><item.icon aria-hidden size={17} /></span>
        <span className="min-w-0 flex-1"><span className="block text-sm font-medium text-ink">{item.label}</span><span className="mt-0.5 block text-xs leading-5 text-ink-2">{item.summary}</span></span>
        <ArrowUpRight aria-hidden size={15} className="shrink-0 text-ink-3" />
      </button>)}
      {matches.length === 0 && <EmptyState title="No matching workspace" detail="Try a shorter term such as images, history or validation." />}
    </div>
  </Dialog>;
}
