import { Cpu } from "lucide-react";
import { siC, siCplusplus, siRust } from "simple-icons";
import type { Language } from "../../../shared/Editor";

export const NAMES: Record<Language, string> = {
  c: "C",
  cpp: "C++",
  rust: "Rust",
  verilog: "Verilog",
};
const LOGOS = { c: siC, cpp: siCplusplus, rust: siRust };

export function LanguageIcon({ language }: { language: Language }) {
  // Verilog has no logo.
  if (language === "verilog") return <Cpu />;
  return (
    <svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
      <path d={LOGOS[language].path} />
    </svg>
  );
}
