import { ArrowIcon, TopicIcon, type Topic } from "./Icons";

export interface QuickItem { topic: Topic; text: string }
interface Props { title: string; items: QuickItem[]; onPick: (text: string) => void; disabled: boolean }

export function QuickReplies({ title, items, onPick, disabled }: Props) {
  return (
    <ul className="quick" aria-label={title}>
      {items.map((q) => (
        <li key={q.text}>
          <button type="button" className="quick__item" onClick={() => onPick(q.text)} disabled={disabled}>
            <span className="quick__icon"><TopicIcon topic={q.topic} /></span>
            <span className="quick__text">{q.text}</span>
            <span className="quick__go"><ArrowIcon /></span>
          </button>
        </li>
      ))}
    </ul>
  );
}
