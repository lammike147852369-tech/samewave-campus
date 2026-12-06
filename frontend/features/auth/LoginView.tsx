import {useState} from 'react';
import {ApiError, type Me} from '../../lib/api';
import {emailProblem, normalizeEmail} from '../../lib/email';
import type {AppCtx} from '../../lib/app';
import {useI18n} from '../../i18n';
import {OrbitFrame, ringPositions} from '../../components/Orbit';

/** Email-code login. Passwords are never used for student accounts. */
export function LoginView({ctx, onLoggedIn}: {ctx: AppCtx; onLoggedIn: () => void}) {
  const {t} = useI18n();
  const {api, busy, config, run, notify, adopt} = ctx;
  const [email, setEmail] = useState(''), [sentEmail, setSentEmail] = useState(''), [code, setCode] = useState('');
  const [emailError, setEmailError] = useState('');
  const domains = config?.allowed_email_domains || [];
  const domainText = domains.map(d => '@' + d).join(' / ');
  const requestCode = () => run(async () => {
    // Full-width ＠ ． and 。 are converted first; the box then shows exactly what is sent.
    const clean = normalizeEmail(email);
    setEmail(clean);
    const problem = emailProblem(clean, domains);
    if (problem) {setEmailError(problem.kind === 'domain' ? t.login.emailWrongDomain(domainText) : t.login.emailInvalid); return;}
    setEmailError('');
    try {
      await api.request('/auth/email-code', 'POST', {email: clean});
    } catch (error) {
      // The server's answer about the address itself belongs next to the box, not in a passing notice.
      if (error instanceof ApiError && (error.status === 400 || error.status === 403)) {setEmailError(error.message); return;}
      throw error;
    }
    setSentEmail(clean); setCode('');
    notify(config?.mail_mode === 'development' ? t.login.codeSentDev : t.login.codeSent);
  });
  const verify = () => run(async () => {
    if (!sentEmail) throw new Error(t.login.needCode);
    const result = await api.request<{csrf: string}>('/auth/verify', 'POST', {email: sentEmail, code});
    api.setSession(result.csrf);
    adopt(await api.request<Me>('/me'));
    setCode(''); onLoggedIn(); notify(t.login.loggedIn);
  });
  const wordPositions = ringPositions([1, 2, 1, 2, 1, 2, 2]);
  return <div className="register-layout">
    <section className="register-intro">
      <p className="eyebrow">SAME CAMPUS. SAME WAVELENGTH.</p>
      <h1>{t.login.title1}<br/>{t.login.title2Before}<span className="highlight">{t.login.title2Highlight}</span>{t.login.title2After}</h1>
      <p className="intro-copy">{t.login.intro}</p>
      <OrbitFrame centre="∿">
        {t.popular.slice(0, 7).map((word, i) => <span key={word} className="orbit-word tag" style={wordPositions[i]!}>{word}</span>)}
      </OrbitFrame>
      <div className="intro-points">{t.login.points.map(point => <p key={point}>{point}</p>)}</div>
    </section>
    <section className="form-card">
      <span className="step-label">FIRST, SAY HELLO</span>
      <h2>{t.login.heading}</h2>
      <p className="small">{t.login.explain}</p>
      {config?.mail_mode === 'development' ? <div className="info-banner">{t.login.devMail}</div> : <p className="small">{t.login.mailNote}</p>}
      <form onSubmit={e => {e.preventDefault(); void requestCode();}}>
        <fieldset disabled={busy || !config}>
          <label className="field"><span>{t.login.email}</span>
            {/* type="text": the browser's own email check would block a full-width ＠ before we can convert it. */}
            <input type="text" inputMode="email" name="email" autoComplete="email" autoCapitalize="none" spellCheck={false}
              placeholder={domains.length ? 'you@' + domains[0] : 'you@example.test'} required value={email}
              aria-invalid={emailError ? true : undefined} aria-describedby={emailError ? 'email-error' : undefined}
              onChange={e => {setEmail(e.target.value); setEmailError(''); if (normalizeEmail(e.target.value) !== sentEmail) {setSentEmail(''); setCode('');}}}/>
          </label>
          {emailError && <p id="email-error" className="field-error" role="alert">{emailError}</p>}
          {domains.length > 0 && <p className="small">{t.login.domainOnly(domainText)}</p>}
          <button className="outline wide" type="submit">{sentEmail ? t.login.resend : t.login.getCode}</button>
        </fieldset>
      </form>
      <form onSubmit={e => {e.preventDefault(); void verify();}}>
        <fieldset disabled={busy || !sentEmail}>
          <label className="field"><span>{t.login.code}</span>
            <input inputMode="numeric" autoComplete="one-time-code" pattern="[0-9]{6}" maxLength={6} required value={code}
              onChange={e => setCode(e.target.value)} placeholder={t.login.codePlaceholder}/>
          </label>
          <button className="primary wide" type="submit">{t.login.submit}</button>
        </fieldset>
      </form>
      <p className="small footer-note">{t.login.privacy}</p>
    </section>
  </div>;
}
