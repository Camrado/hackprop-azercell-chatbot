export function TypingIndicator({ label }: { label: string }) {
  return (
    <div className="bubble-row bubble-row--assistant" role="status" aria-label={label}>
      <div className="bubble bubble--assistant typing"><span /><span /><span /></div>
    </div>
  );
}
