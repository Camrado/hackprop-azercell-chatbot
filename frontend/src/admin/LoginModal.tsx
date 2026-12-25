import { useEffect, useRef, useState, type FormEvent } from "react";
import { CloseIcon } from "../components/Icons";
import { strings } from "../i18n";
import { useDialogFocus } from "../useDialogFocus";
import { login } from "./api";

interface Props { onClose?: () => void; onSuccess: () => void; inline?: boolean }

export const LOGIN_ERROR = "Yanlış istifadəçi adı və ya şifrə";

/** Username + password. As a modal (from the chat's Admin button) or inline on /admin. */
export function LoginForm({ onClose, onSuccess, inline }: Props) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const boxRef = useRef<HTMLFormElement>(null);
  const firstRef = useRef<HTMLInputElement>(null);

  useDialogFocus(boxRef, { open: !inline, onClose: () => onClose?.(), initial: firstRef });
  useEffect(() => { if (inline) firstRef.current?.focus(); }, [inline]);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (busy) return;
    setBusy(true); setError(null);
    try {
      await login(username, password);
      onSuccess();
    } catch (err: unknown) {
      const status = (err as { status?: number }).status;
      setError(status === 429 ? "Çox sayda uğursuz cəhd. 5 dəqiqə sonra yenidən yoxlayın."
        : status === 401 ? LOGIN_ERROR : strings("az").errorNetwork); // only a 401 means the password was wrong
    } finally {
      setBusy(false);
    }
  };

  const form = (
    <form ref={boxRef} className="adm-login" onSubmit={submit} role={inline ? undefined : "dialog"}
          aria-modal={inline ? undefined : true} aria-labelledby="adm-login-title">
      <div className="adm-login__head">
        <h2 id="adm-login-title">İdarə paneli</h2>
        {!inline && <button type="button" className="icon-btn" aria-label="Bağla" onClick={onClose}><CloseIcon /></button>}
      </div>
      <label className="adm-field"><span>İstifadəçi adı</span>
        <input ref={firstRef} autoComplete="username" value={username} onChange={(e) => setUsername(e.target.value)} required />
      </label>
      <label className="adm-field"><span>Şifrə</span>
        <input type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} required />
      </label>
      {error && <p className="adm-login__error" role="alert">{error}</p>}
      <button type="submit" className="btn adm-btn" disabled={busy}>Daxil ol</button>
    </form>
  );
  if (inline) return <div className="adm-login-page">{form}</div>;
  return <div className="adm-scrim" onMouseDown={(e) => { if (e.target === e.currentTarget) onClose?.(); }}>{form}</div>;
}
