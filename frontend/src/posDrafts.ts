// In-memory only: commercial drafts never enter persistent browser storage.
export type DraftKey = 'sale' | 'quote:new' | `quote:${number}`;
export type DraftChoice = 'keep' | 'discard' | 'stay';
type Active<T> = {
  key: DraftKey;
  dirty: () => boolean;
  busy: () => boolean;
  snapshot: () => T;
  choose: () => Promise<DraftChoice>;
  leaving: () => void;
};

export class PosDraftSession<T> {
  private saved = new Map<DraftKey, T>();
  private active: Active<T> | null = null;
  private pending = false;

  read(key: DraftKey) { return this.saved.get(key); }
  has(key: DraftKey) { return this.saved.has(key); }
  remove(key: DraftKey) { this.saved.delete(key); }
  clear() { this.saved.clear(); }
  get hasWork() { return this.saved.size > 0 || !!this.active?.dirty() || !!this.active?.busy(); }

  register(active: Active<T>) {
    this.active = active;
    return () => { if (this.active === active) this.active = null; };
  }

  async leave(action: () => void) {
    if (this.pending || this.active?.busy()) return false;
    this.pending = true;
    const active = this.active;
    try {
      if (active?.dirty()) {
        const choice = await active.choose();
        if (choice === 'stay' || active.busy()) return false;
        if (choice === 'keep') this.saved.set(active.key, active.snapshot());
        else this.remove(active.key);
      } else if (active) {
        this.remove(active.key);
      }
      active?.leaving();
      action();
      return true;
    } finally { this.pending = false; }
  }

  // A logout is not a navigation: no draft crosses an authenticated session.
  async end(confirm: (hasWork: boolean) => Promise<boolean>, action: () => Promise<void>) {
    if (this.pending || this.active?.busy()) return false;
    this.pending = true;
    try {
      // Always ask, even when the session has no draft. Never discard an
      // in-progress commercial operation if it became busy during the dialog.
      if (!await confirm(this.hasWork) || this.active?.busy()) return false;
      await action();
      this.clear();
      return true;
    } finally { this.pending = false; }
  }
}

// Refresh availability without changing the quantities, manually entered prices or
// selected packaging. Missing/archived products or packaging must block validation.
export function refreshDraftLines<P extends {id:number;active?:boolean;stock:string;packagings:{id:number;archived?:boolean}[]}, L extends {product:P;pack:string}>(lines:L[], fresh:P[]):L[] {
  const byId = new Map(fresh.map(product => [product.id, product]));
  return lines.map(line => {
    const current=byId.get(line.product.id);
    if (!current) return {...line, product:{...line.product,active:false,stock:'0'}};
    const selected = line.product.packagings.find(pack => String(pack.id)===line.pack);
    const missing = selected && !current.packagings.some(pack=>pack.id===selected.id);
    return {...line,product:{...current,packagings:missing?[...current.packagings,{...selected,archived:true}]:current.packagings}};
  });
}
