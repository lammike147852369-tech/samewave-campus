import type {AppCtx} from '../../lib/app';
import {useI18n} from '../../i18n';

/** Shown once after an account-deletion request. The receipt is not stored anywhere in the browser. */
export function ReceiptView({ctx, receipt, onBack}: {ctx: AppCtx; receipt: string; onBack: () => void}) {
  const {t} = useI18n();
  const {api, busy, run, notify} = ctx;
  return <section className="form-card">
    <h1>{t.receipt.title}</h1>
    <p>{t.receipt.text}</p>
    <code className="receipt">{receipt}</code>
    <button className="outline" disabled={busy} onClick={() => void run(async () => {
      const result = await api.request<{status: string}>('/me/deletion-status?receipt=' + encodeURIComponent(receipt));
      notify(result.status === 'complete' ? t.receipt.done : t.receipt.waiting);
    })}>{t.receipt.check}</button>
    <button className="outline" onClick={onBack}>{t.receipt.back}</button>
  </section>;
}
