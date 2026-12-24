import type { CaseCheckOut, CheckOut } from "../api/types";
import { humanize } from "../lib/format";
import { checkTone } from "../lib/status";
import { Tag } from "./ui";

/** The mockup's checklist: a pass/fail/warn tag, then the rule and its one-sentence message. */
export function CheckList({ checks }: { checks: (CheckOut | CaseCheckOut)[] }) {
  return (
    <ul className="checklist">
      {checks.map((c) => (
        <li key={c.name}>
          <Tag tone={checkTone(c.status)}>{c.status}</Tag>
          <span>
            <span className="fig">{c.name}</span>
            {c.blocking ? "" : " (not blocking)"}
            {c.reason ? ` · ${humanize(c.reason)}` : ""}
            <span className="sub">{c.message}</span>
          </span>
        </li>
      ))}
    </ul>
  );
}
