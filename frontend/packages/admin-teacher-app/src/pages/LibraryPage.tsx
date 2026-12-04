import { useState, type FormEvent } from "react";
import { AppShell } from "../components/layout/AppShell";
import { ModuleGate } from "../components/ModuleGate";
import { Card } from "../components/ui/Card";
import { Button } from "../components/ui/Button";
import { SelectField, TextField } from "../components/ui/Field";
import { Tabs } from "../components/ui/Confidential";
import { PupilPicker } from "../components/PupilPicker";
import { useAuthStore } from "../lib/authStore";
import { decodeJwtClaims } from "../lib/jwt";
import { LIBRARY_DELETE_ROLES, canSee } from "../lib/roles";
import { useBooks, useBorrowBook, useDeleteBook, useLoans, useReturnBook, useSaveBook, type LibraryBook } from "../lib/queries/modules";
import { errorMessage } from "../lib/queries/util";

const todayIso = () => new Date().toLocaleDateString("en-CA");
const plusDays = (n: number) => { const d = new Date(); d.setDate(d.getDate() + n); return d.toLocaleDateString("en-CA"); };

export function LibraryPage() {
  return (
    <AppShell>
      <ModuleGate module="library" label="Library"><LibraryBody /></ModuleGate>
    </AppShell>
  );
}

function BookForm({ book, onDone }: { book: LibraryBook | null; onDone: () => void }) {
  const save = useSaveBook();
  const [title, setTitle] = useState(book?.title ?? "");
  const [author, setAuthor] = useState(book?.author ?? "");
  const [isbn, setIsbn] = useState(book?.isbn ?? "");
  const [copies, setCopies] = useState(String(book?.total_copies ?? 1));
  function submit(e: FormEvent) {
    e.preventDefault();
    save.mutate({ id: book?.id, title: title.trim(), author: author.trim(), isbn: isbn.trim(), total_copies: Number(copies) }, { onSuccess: onDone });
  }
  return (
    <form onSubmit={submit} className="space-y-4">
      <TextField label="Title" id="book-title" value={title} onChange={(e) => setTitle(e.target.value)} required maxLength={255} />
      <TextField label="Author" id="book-author" value={author} onChange={(e) => setAuthor(e.target.value)} maxLength={200} />
      <div className="grid grid-cols-2 gap-3">
        <TextField label="ISBN (optional)" id="book-isbn" value={isbn} onChange={(e) => setIsbn(e.target.value)} maxLength={20} />
        <TextField label="Copies owned" id="book-copies" type="number" min={1} max={1000} value={copies} onChange={(e) => setCopies(e.target.value)} required />
      </div>
      {save.isError && <p role="alert" className="text-sm text-stamp">{errorMessage(save.error)}</p>}
      <div className="flex gap-2">
        <Button type="submit" disabled={save.isPending || !title.trim()}>{book ? "Save changes" : "Add book"}</Button>
        {book && <Button type="button" variant="secondary" onClick={onDone}>Cancel</Button>}
      </div>
    </form>
  );
}

function LendForm({ book, onDone }: { book: LibraryBook; onDone: () => void }) {
  const borrow = useBorrowBook();
  const [pupil, setPupil] = useState("");
  const [from, setFrom] = useState(todayIso());
  const [due, setDue] = useState(plusDays(14));
  return (
    <form className="mt-4 pt-4 border-t border-ink/10 space-y-3"
      onSubmit={(e) => { e.preventDefault(); borrow.mutate({ book: book.id, pupil, borrowed_date: from, due_date: due }, { onSuccess: onDone }); }}>
      <PupilPicker id={`lend-pupil-${book.id}`} value={pupil} onChange={setPupil} />
      <div className="grid grid-cols-2 gap-3">
        <TextField label="Lent on" id={`lend-from-${book.id}`} type="date" value={from} onChange={(e) => setFrom(e.target.value)} required />
        <TextField label="Due back" id={`lend-due-${book.id}`} type="date" min={from} value={due} onChange={(e) => setDue(e.target.value)} required />
      </div>
      {borrow.isError && <p role="alert" className="text-sm text-stamp">{errorMessage(borrow.error)}</p>}
      <div className="flex gap-2">
        <Button type="submit" disabled={!pupil || borrow.isPending}>Lend book</Button>
        <Button type="button" variant="secondary" onClick={onDone}>Cancel</Button>
      </div>
    </form>
  );
}

function BooksTab() {
  const role = useAuthStore((s) => (s.tokens ? decodeJwtClaims(s.tokens.access)?.role : undefined));
  const [search, setSearch] = useState("");
  const books = useBooks(search.trim());
  const del = useDeleteBook();
  const [editing, setEditing] = useState<string | null>(null);
  const [lending, setLending] = useState<string | null>(null);
  return (
    <div className="grid gap-6 lg:grid-cols-[minmax(0,22rem)_1fr]">
      <Card>
        <h2 className="font-display text-xl font-medium text-ink mb-4">Add a book</h2>
        <BookForm key="new" book={null} onDone={() => undefined} />
      </Card>
      <div>
        <div className="flex items-end justify-between gap-3 mb-4">
          <h2 className="font-display text-xl font-medium text-ink">Catalogue</h2>
          <input aria-label="Search books" placeholder="Title, author or ISBN…" value={search} onChange={(e) => setSearch(e.target.value)} className="border border-ink/20 bg-white rounded-sm px-3 py-1.5 text-sm w-52" />
        </div>
        {books.isLoading && <p className="text-sm text-ink/50">Loading…</p>}
        {books.data?.length === 0 && <p className="text-sm text-ink/40">{search ? "No match." : "No books yet."}</p>}
        <ul className="space-y-3">
          {books.data?.map((b) => (
            <li key={b.id}>
              <Card className="py-4">
                <div className="flex items-start justify-between gap-3">
                  <div>
                    <h3 className="font-semibold text-ink">{b.title}</h3>
                    <p className="text-sm text-ink/60">{b.author || "Author not recorded"}{b.isbn && ` · ISBN ${b.isbn}`}</p>
                    <p className={`text-xs mt-1 font-semibold ${b.available_copies === 0 ? "text-stamp" : "text-chalkboard"}`}>{b.available_copies} of {b.total_copies} on the shelf</p>
                  </div>
                  <div className="flex gap-3 text-sm shrink-0">
                    <button className="underline underline-offset-2 text-chalkboard disabled:opacity-40 disabled:no-underline" disabled={b.available_copies === 0} onClick={() => { setLending(lending === b.id ? null : b.id); setEditing(null); }}>Lend</button>
                    <button className="underline underline-offset-2 text-ink/70" onClick={() => { setEditing(editing === b.id ? null : b.id); setLending(null); }}>Edit</button>
                    {canSee(role, LIBRARY_DELETE_ROLES) && (
                      <button className="text-xs text-stamp underline underline-offset-2" disabled={del.isPending}
                        onClick={() => { if (window.confirm(`Delete “${b.title}” from the catalogue?`)) del.mutate(b.id); }}>Delete</button>
                    )}
                  </div>
                </div>
                {lending === b.id && <LendForm book={b} onDone={() => setLending(null)} />}
                {editing === b.id && <div className="mt-4 pt-4 border-t border-ink/10"><BookForm book={b} onDone={() => setEditing(null)} /></div>}
              </Card>
            </li>
          ))}
        </ul>
        {del.isError && <p role="alert" className="text-sm text-stamp mt-2">{errorMessage(del.error)}</p>}
      </div>
    </div>
  );
}

function LoansTab() {
  const [status, setStatus] = useState<"out" | "overdue" | "returned" | "all">("out");
  const loans = useLoans(status);
  const ret = useReturnBook();
  return (
    <div>
      <div className="w-56 mb-4">
        <SelectField label="Show" id="loan-status" value={status} onChange={(v) => setStatus(v as typeof status)}
          options={[{ value: "out", label: "Out now" }, { value: "overdue", label: "Overdue" }, { value: "returned", label: "Returned" }, { value: "all", label: "All loans" }]} />
      </div>
      {loans.isLoading && <p className="text-sm text-ink/50">Loading…</p>}
      {loans.data?.length === 0 && <p className="text-sm text-ink/40">No loans here.</p>}
      <ul className="space-y-3">
        {loans.data?.map((l) => (
          <li key={l.id}>
            <Card className="py-4 flex items-center justify-between gap-4">
              <div>
                <h3 className="font-semibold text-ink">{l.book_title}</h3>
                <p className="text-sm text-ink/70">{l.pupil_name} <span className="text-ink/50">{l.pupil_admission_number}</span></p>
                <p className="text-xs text-ink/60">Lent {l.borrowed_date} · due {l.due_date}{l.returned_date && ` · returned ${l.returned_date}`}</p>
              </div>
              {l.returned_date ? (
                <span className="text-xs font-semibold uppercase tracking-wide text-ink/50">Returned</span>
              ) : (
                <div className="text-right">
                  {l.is_overdue && <p className="text-xs font-semibold uppercase tracking-wide text-stamp mb-1">Overdue</p>}
                  <Button variant="secondary" disabled={ret.isPending} onClick={() => ret.mutate({ loan: l.id, returned_date: todayIso() })}>Mark returned today</Button>
                </div>
              )}
            </Card>
          </li>
        ))}
      </ul>
      {ret.isError && <p role="alert" className="text-sm text-stamp mt-2">{errorMessage(ret.error)}</p>}
    </div>
  );
}

function LibraryBody() {
  const [tab, setTab] = useState<"books" | "loans">("books");
  return (
    <>
      <h1 className="font-display text-3xl font-medium text-ink mb-1">Library</h1>
      <p className="text-ink/60 text-sm mb-6">Books, lending and returns.</p>
      <Tabs tabs={[{ key: "books", label: "Books" }, { key: "loans", label: "Loans" }]} value={tab} onChange={setTab} label="Library sections" />
      {tab === "books" ? <BooksTab /> : <LoansTab />}
    </>
  );
}
