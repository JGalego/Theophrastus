import { Check, Pencil, Search, Trash } from "lucide-react";
import { type SubmitEvent, useState } from "react";
import { type Project, type RunSummary, request, send, useAction, useResource } from "./api";
import { Link } from "./router";
import { StatusLabel, Tally } from "./Tally";

export function Projects() {
  const { data: projects, problem, reload } = useResource<Project[]>("/projects");
  const [query, setQuery] = useState("");
  if (!projects) return problem && <p role="alert">{problem}</p>;
  if (projects.length === 0) {
    return (
      <>
        <h1>Projects</h1>
        <p>
          Nothing has been verified yet. <Link href="/">Start the first run</Link>
        </p>
      </>
    );
  }
  const words = query.toLowerCase().split(/\s+/);
  const found = projects.filter(({ name, origin, runs }) => {
    const text = [name, origin, ...runs.map((run) => run.objective)].join(" ").toLowerCase();
    return words.every((word) => text.includes(word));
  });
  return (
    <>
      <h1>Projects</h1>
      <label className="search">
        <Search />
        <input
          type="search"
          aria-label="Search"
          placeholder="Search projects and objectives"
          value={query}
          onChange={(event) => setQuery(event.target.value)}
        />
      </label>
      {found.length === 0 && <p>No project matches.</p>}
      {found.map((project) => (
        <ProjectView key={project.id} project={project} onChange={reload} />
      ))}
    </>
  );
}

function ProjectView({ project, onChange }: { project: Project; onChange: () => void }) {
  const [name, setName] = useState<string>();
  const { problem, act } = useAction();

  function rename(event: SubmitEvent) {
    event.preventDefault();
    act(async () => {
      await send("PATCH", `/projects/${project.id}`, { name });
      setName(undefined);
      onChange();
    });
  }

  function remove() {
    if (!confirm(`Delete ${project.name} with all its runs and evidence?`)) return;
    act(async () => {
      await request(`/projects/${project.id}`, { method: "DELETE" });
      onChange();
    });
  }

  return (
    <article className="project">
      <header>
        {name === undefined ? (
          <>
            <h2>{project.name}</h2>
            <button
              type="button"
              className="icon"
              aria-label="Rename"
              onClick={() => setName(project.name)}
            >
              <Pencil />
            </button>
            <button type="button" className="icon" aria-label="Delete" onClick={remove}>
              <Trash />
            </button>
          </>
        ) : (
          <form onSubmit={rename}>
            <input
              aria-label="Name"
              required
              value={name}
              onChange={(event) => setName(event.target.value)}
            />
            <button type="submit" className="icon" aria-label="Save">
              <Check />
            </button>
          </form>
        )}
      </header>
      {problem && <p role="alert">{problem}</p>}
      <p className="muted">{project.origin}</p>
      <ul>
        {project.runs.map((run) => (
          <RunRow key={run.id} run={run} />
        ))}
      </ul>
    </article>
  );
}

function RunRow({ run }: { run: RunSummary }) {
  return (
    <li>
      <Link href={`/runs/${run.id}`}>{run.objective}</Link>
      <span>
        {run.status === "completed" ? (
          <Tally verdicts={run.verdicts} />
        ) : (
          <StatusLabel status={run.status} />
        )}
      </span>
      <time dateTime={run.created_at} className="muted">
        {new Date(run.created_at).toLocaleString(undefined, {
          dateStyle: "medium",
          timeStyle: "short",
        })}
      </time>
    </li>
  );
}
