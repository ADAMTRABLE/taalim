import { useState, type FormEvent } from "react";
import { AppShell } from "../components/layout/AppShell";
import { Card } from "../components/ui/Card";
import { Button } from "../components/ui/Button";
import { TextField, SelectField } from "../components/ui/Field";
import {
  useAcademicYears,
  useCreateAcademicYear,
  useSetCurrentAcademicYear,
  useTerms,
  useCreateTerm,
  useClassLevels,
  useCreateClassLevel,
  useSubjects,
  useCreateSubject,
  useStreams,
  useCreateStream,
} from "../lib/queries/academics";
import { useTermAction } from "../lib/queries/termRules";
import { PeriodsSection } from "./setup/PeriodsSection";
import { SubjectsPerClassSection } from "./setup/SubjectsPerClassSection";

/**
 * Phase 2's "Admin setup wizard" (roadmap Frontend column) — presented
 * as sectioned panels rather than a strict linear multi-step wizard,
 * since a School Admin genuinely does come back to add a new term or
 * subject mid-year, not just once at onboarding. Each section is
 * independently useful, not gated behind completing the previous one.
 */
export function SetupPage() {
  return (
    <AppShell>
      <h1 className="font-display text-3xl font-medium text-ink mb-1">School Setup</h1>
      <p className="text-ink/60 text-sm mb-10">
        Configure the academic structure your school runs on — years, terms, classes, and subjects.
      </p>

      <div className="space-y-10">
        <AcademicYearsSection />
        <TermsSection />
        <ClassLevelsSection />
        <SubjectsSection />
        <StreamsSection />
        <SubjectsPerClassSection />
        <PeriodsSection />
      </div>
    </AppShell>
  );
}

function SectionShell({
  title,
  description,
  children,
}: {
  title: string;
  description: string;
  children: React.ReactNode;
}) {
  return (
    <section>
      <h2 className="font-display text-xl font-medium text-ink mb-1">{title}</h2>
      <p className="text-ink/50 text-sm mb-4">{description}</p>
      <Card>{children}</Card>
    </section>
  );
}

function ErrorNote({ error }: { error: unknown }) {
  if (!error) return null;
  const message =
    typeof error === "object" && error && "detail" in error
      ? String((error as { detail: unknown }).detail)
      : "Something went wrong — check the details and try again.";
  return <p role="alert" className="text-sm text-stamp mt-3">{message}</p>;
}

// --- Academic Years --------------------------------------------------

function AcademicYearsSection() {
  const { data: years, isLoading } = useAcademicYears();
  const createYear = useCreateAcademicYear();
  const setCurrent = useSetCurrentAcademicYear();

  const [name, setName] = useState("");
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");

  function handleSubmit(e: FormEvent) {
    e.preventDefault();
    createYear.mutate(
      { name, start_date: startDate, end_date: endDate },
      { onSuccess: () => { setName(""); setStartDate(""); setEndDate(""); } },
    );
  }

  return (
    <SectionShell title="1. Academic Years" description='e.g. "2026" — the top-level time boundary everything else sits inside.'>
      {isLoading ? (
        <p className="text-sm text-ink/50">Loading…</p>
      ) : (
        <ul className="mb-4 divide-y divide-ink/10">
          {years?.map((year) => (
            <li key={year.id} className="flex items-center justify-between py-2 text-sm">
              <span className="font-data">{year.name}</span>
              <span className="text-ink/50">{year.start_date} – {year.end_date}</span>
              {year.is_current ? (
                <span className="text-xs uppercase tracking-wide text-marigold font-semibold">Current</span>
              ) : (
                <button
                  onClick={() => setCurrent.mutate(year.id)}
                  className="text-xs text-ink/60 hover:text-ink underline underline-offset-2"
                >
                  Set as current
                </button>
              )}
            </li>
          ))}
          {years?.length === 0 && <p className="text-sm text-ink/40 py-2">No academic years yet.</p>}
        </ul>
      )}

      <form onSubmit={handleSubmit} className="grid grid-cols-3 gap-3 items-end">
        <TextField label="Name" id="ay-name" value={name} onChange={(e) => setName(e.target.value)} placeholder="2026" required />
        <TextField label="Start date" id="ay-start" type="date" value={startDate} onChange={(e) => setStartDate(e.target.value)} required />
        <TextField label="End date" id="ay-end" type="date" value={endDate} onChange={(e) => setEndDate(e.target.value)} required />
        <div className="col-span-3">
          <Button type="submit" disabled={createYear.isPending}>
            {createYear.isPending ? "Adding…" : "Add academic year"}
          </Button>
        </div>
      </form>
      <ErrorNote error={createYear.error} />
    </SectionShell>
  );
}

// --- Terms -------------------------------------------------------------

function TermsSection() {
  const { data: years } = useAcademicYears();
  const { data: terms, isLoading } = useTerms();
  const createTerm = useCreateTerm();
  const act = useTermAction();

  const [academicYear, setAcademicYear] = useState("");
  const [name, setName] = useState("");
  const [sequence, setSequence] = useState("1");
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");

  function handleSubmit(e: FormEvent) {
    e.preventDefault();
    createTerm.mutate(
      { academic_year: academicYear, name, sequence: Number(sequence), start_date: startDate, end_date: endDate },
      { onSuccess: () => { setName(""); setStartDate(""); setEndDate(""); } },
    );
  }

  const yearName = (id: string) => years?.find((y) => y.id === id)?.name ?? id;

  return (
    <SectionShell title="2. Terms" description='e.g. "Term 1", "Term 2" — usually three per academic year in Uganda, but configurable.'>
      {isLoading ? (
        <p className="text-sm text-ink/50">Loading…</p>
      ) : (
        <ul className="mb-4 divide-y divide-ink/10">
          {terms?.map((term) => (
            <li key={term.id} className="flex items-center justify-between py-2 text-sm">
              <span className="font-data">{term.name}</span>
              <span className="text-ink/50">{yearName(term.academic_year)}</span>
              <span className="text-ink/50">{term.start_date} – {term.end_date}</span>
              <span className="flex items-center gap-2">
                {term.is_current && <span className="text-xs font-semibold text-chalkboard-light">CURRENT</span>}
                <span className={`text-xs font-semibold uppercase ${(term as any).status === "closed" ? "text-stamp" : "text-ink/50"}`}>{(term as any).status ?? "open"}</span>
                {(term as any).status === "closed" ? (
                  <button type="button" className="text-xs underline" onClick={() => { const reason = window.prompt("Why reopen this term?"); if (reason) act.mutate({ id: term.id, action: "reopen", reason }); }}>Reopen</button>
                ) : (
                  <>
                    {!term.is_current && <button type="button" className="text-xs underline" onClick={() => act.mutate({ id: term.id, action: "set-current" })}>Make current</button>}
                    <button type="button" className="text-xs underline" onClick={() => { if (window.confirm(`Close ${term.name}? Marks, attendance and timetable will be locked.`)) act.mutate({ id: term.id, action: "close" }); }}>Close term</button>
                  </>
                )}
              </span>
            </li>
          ))}
          {terms?.length === 0 && <p className="text-sm text-ink/40 py-2">No terms yet.</p>}
        </ul>
      )}

      <form onSubmit={handleSubmit} className="grid grid-cols-2 md:grid-cols-5 gap-3 items-end">
        <SelectField
          label="Academic year"
          id="term-year"
          value={academicYear}
          onChange={setAcademicYear}
          placeholder="Choose…"
          required
          options={(years ?? []).map((y) => ({ value: y.id, label: y.name }))}
        />
        <TextField label="Name" id="term-name" value={name} onChange={(e) => setName(e.target.value)} placeholder="Term 1" required />
        <TextField label="Sequence" id="term-seq" type="number" min={1} value={sequence} onChange={(e) => setSequence(e.target.value)} required />
        <TextField label="Start date" id="term-start" type="date" value={startDate} onChange={(e) => setStartDate(e.target.value)} required />
        <TextField label="End date" id="term-end" type="date" value={endDate} onChange={(e) => setEndDate(e.target.value)} required />
        <div className="col-span-2 md:col-span-5">
          <Button type="submit" disabled={createTerm.isPending}>
            {createTerm.isPending ? "Adding…" : "Add term"}
          </Button>
        </div>
      </form>
      <ErrorNote error={createTerm.error ?? act.error} />
    </SectionShell>
  );
}

// --- Class Levels --------------------------------------------------------

function ClassLevelsSection() {
  const { data: classLevels, isLoading } = useClassLevels();
  const createClassLevel = useCreateClassLevel();
  const [name, setName] = useState("");
  const [sequence, setSequence] = useState("");
  const [seats, setSeats] = useState("");

  function handleSubmit(e: FormEvent) {
    e.preventDefault();
    createClassLevel.mutate(
      { name, sequence: Number(sequence), capacity: seats ? Number(seats) : null },
      { onSuccess: () => { setName(""); setSequence(""); setSeats(""); } },
    );
  }

  return (
    <SectionShell title="3. Class Levels" description='e.g. "P1" through "P7" — the grade levels your school teaches.'>
      {isLoading ? (
        <p className="text-sm text-ink/50">Loading…</p>
      ) : (
        <ul className="mb-4 flex flex-wrap gap-2">
          {classLevels?.map((cl) => (
            <li key={cl.id} className="font-data text-sm bg-manila-dark px-3 py-1 rounded-sm">
              {cl.name}{cl.capacity ? <span className="text-ink/50"> · {cl.capacity} seats</span> : null}
            </li>
          ))}
          {classLevels?.length === 0 && <p className="text-sm text-ink/40">No class levels yet.</p>}
        </ul>
      )}

      <form onSubmit={handleSubmit} className="grid grid-cols-2 gap-3 items-end">
        <TextField label="Name" id="cl-name" value={name} onChange={(e) => setName(e.target.value)} placeholder="P5" required />
        <TextField label="Sequence" id="cl-seq" type="number" min={1} value={sequence} onChange={(e) => setSequence(e.target.value)} placeholder="5" required />
        <TextField label="Seats (optional)" id="cl-seats" type="number" min={1} value={seats} onChange={(e) => setSeats(e.target.value)} placeholder="60" />
        <div className="col-span-2">
          <Button type="submit" disabled={createClassLevel.isPending}>
            {createClassLevel.isPending ? "Adding…" : "Add class level"}
          </Button>
        </div>
      </form>
      <ErrorNote error={createClassLevel.error} />
    </SectionShell>
  );
}

// --- Subjects --------------------------------------------------------

function SubjectsSection() {
  const { data: subjects, isLoading } = useSubjects();
  const createSubject = useCreateSubject();
  const [name, setName] = useState("");
  const [code, setCode] = useState("");

  function handleSubmit(e: FormEvent) {
    e.preventDefault();
    createSubject.mutate({ name, code: code || undefined }, { onSuccess: () => { setName(""); setCode(""); } });
  }

  return (
    <SectionShell title="4. Subjects" description="The subject catalog — supports both thematic (lower primary) and subject-based (upper primary) curricula.">
      {isLoading ? (
        <p className="text-sm text-ink/50">Loading…</p>
      ) : (
        <ul className="mb-4 flex flex-wrap gap-2">
          {subjects?.map((s) => (
            <li key={s.id} className="text-sm bg-manila-dark px-3 py-1 rounded-sm">
              {s.name}
            </li>
          ))}
          {subjects?.length === 0 && <p className="text-sm text-ink/40">No subjects yet.</p>}
        </ul>
      )}

      <form onSubmit={handleSubmit} className="grid grid-cols-2 gap-3 items-end">
        <TextField label="Name" id="subj-name" value={name} onChange={(e) => setName(e.target.value)} placeholder="Mathematics" required />
        <TextField label="Code (optional)" id="subj-code" value={code} onChange={(e) => setCode(e.target.value)} placeholder="MTC" />
        <div className="col-span-2">
          <Button type="submit" disabled={createSubject.isPending}>
            {createSubject.isPending ? "Adding…" : "Add subject"}
          </Button>
        </div>
      </form>
      <ErrorNote error={createSubject.error} />
    </SectionShell>
  );
}

// --- Streams -------------------------------------------------------------

function StreamsSection() {
  const { data: streams, isLoading } = useStreams();
  const { data: classLevels } = useClassLevels();
  const { data: years } = useAcademicYears();
  const createStream = useCreateStream();

  const [classLevel, setClassLevel] = useState("");
  const [academicYear, setAcademicYear] = useState("");
  const [name, setName] = useState("");
  const [seats, setSeats] = useState("");

  function handleSubmit(e: FormEvent) {
    e.preventDefault();
    createStream.mutate(
      { class_level: classLevel, academic_year: academicYear, name, capacity: seats ? Number(seats) : null },
      { onSuccess: () => { setName(""); setSeats(""); } },
    );
  }


  return (
    <SectionShell title="5. Streams (optional)" description='A stream is a section of one class, shown as "P7 - Blue". Pick the class, then type only the stream name (Blue). A class with streams must place every pupil in one of them.'>
      {isLoading ? (
        <p className="text-sm text-ink/50">Loading…</p>
      ) : (
        <ul className="mb-4 divide-y divide-ink/10">
          {streams?.map((s) => (
            <li key={s.id} className="flex items-center gap-3 py-2 text-sm">
              <span className="font-data">{s.label}</span>{s.capacity ? <span className="text-ink/50 text-xs">{s.capacity} seats</span> : null}
            </li>
          ))}
          {streams?.length === 0 && <p className="text-sm text-ink/40 py-2">No streams yet — that's fine if your classes don't need them.</p>}
        </ul>
      )}

      <form onSubmit={handleSubmit} className="grid grid-cols-3 gap-3 items-end">
        <SelectField
          label="Class level"
          id="stream-class"
          value={classLevel}
          onChange={setClassLevel}
          placeholder="Choose…"
          required
          options={(classLevels ?? []).map((c) => ({ value: c.id, label: c.name }))}
        />
        <SelectField
          label="Academic year"
          id="stream-year"
          value={academicYear}
          onChange={setAcademicYear}
          placeholder="Choose…"
          required
          options={(years ?? []).map((y) => ({ value: y.id, label: y.name }))}
        />
        <TextField label="Stream name" id="stream-name" value={name} onChange={(e) => setName(e.target.value)} placeholder="Blue" required />
        <TextField label="Seats (optional)" id="stream-seats" type="number" min={1} value={seats} onChange={(e) => setSeats(e.target.value)} />
        <div className="col-span-3">
          <Button type="submit" disabled={createStream.isPending}>
            {createStream.isPending ? "Adding…" : "Add stream"}
          </Button>
        </div>
      </form>
      <ErrorNote error={createStream.error} />
    </SectionShell>
  );
}
