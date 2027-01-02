import "@fontsource-variable/ibm-plex-sans";
import "@fontsource/ibm-plex-mono";
import "../../shared/theme.css";
import "../../shared/layout.css";
import "./app.css";
import {
  BookOpen,
  FlaskConical,
  FolderClock,
  MessageSquare,
  Settings,
  ShieldCheck,
} from "lucide-react";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import mark from "../../site/public/mark.svg?url";
import { Chat } from "./Chat";
import { ExamplePage, Examples } from "./Examples";
import { NewRun } from "./NewRun";
import { Projects } from "./Projects";
import { RunPage } from "./RunPage";
import { Link, usePath } from "./router";
import { Setup } from "./Setup";

const PAGES = [
  { href: "/", title: "New", Icon: ShieldCheck, Page: NewRun },
  { href: "/chat", title: "Chat", Icon: MessageSquare, Page: Chat },
  { href: "/examples", title: "Examples", Icon: FlaskConical, Page: Examples },
  { href: "/projects", title: "Projects", Icon: FolderClock, Page: Projects },
  { href: "/setup", title: "Setup", Icon: Settings, Page: Setup },
];

function App() {
  const path = usePath();
  const run = path.match(/^\/runs\/(\w+)$/)?.[1];
  const example = path.match(/^\/examples\/([\w-]+)$/)?.[1];
  const chat = path.match(/^\/chat\/(\w+)$/)?.[1];
  const page = PAGES.find(({ href }) => href === (chat ? "/chat" : path));
  return (
    <>
      <header>
        <Link className="home" href="/" aria-label="Theophrastus">
          <img className="portrait" src={mark} alt="" />
          <span className="name">Theophrastus</span>
        </Link>
        <nav>
          {PAGES.map(({ href, title, Icon }) => (
            <Link
              key={href}
              href={href}
              aria-label={title}
              aria-current={page?.href === href ? "page" : undefined}
            >
              <Icon />
              <span className="label">{title}</span>
            </Link>
          ))}
          <a href="https://theophrastus.fun/docs/" aria-label="Docs">
            <BookOpen />
            <span className="label">Docs</span>
          </a>
        </nav>
      </header>
      <main>
        {run ? (
          <RunPage key={run} id={run} />
        ) : chat ? (
          <Chat head={chat} />
        ) : example ? (
          <ExamplePage key={example} name={example} />
        ) : page ? (
          <page.Page />
        ) : (
          <p>Nothing exists here.</p>
        )}
      </main>
    </>
  );
}

const root = document.querySelector("#root");
if (root) {
  createRoot(root).render(
    <StrictMode>
      <App />
    </StrictMode>,
  );
}
