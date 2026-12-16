import { parseIsoDate, startOfWeek, toIsoDate } from "./dates";
import { resourceDisplayName } from "./resourceLabels";
import { useEffect, useMemo, useRef, useState } from "react";

import {
  CommunicationBatch,
  ProjectCommunicationDraft,
  ProjectCommunicationPreview,
  ProjectCommunicationReview,
  downloadProjectCommunicationDrafts,
  getProjectCommunicationPreview,
  listProjectCommunicationBatches,
  prepareProjectCommunicationBatch,
  projectCommunicationBatchAction,
  renderProjectCommunicationReviewHtml,
} from "./communicationsApi";

function nextMondayIso() {
  const today = new Date();
  const day = today.getDay();
  const daysUntilMonday = day === 0 ? 1 : 8 - day;
  const next = new Date(today);
  next.setDate(today.getDate() + daysUntilMonday);
  return toIsoDate(next);
}

function formatDateTime(value: string | null) {
  if (!value) return "—";
  return new Intl.DateTimeFormat("fr-CA", {
    dateStyle: "medium",
    timeStyle: "short",
  }).format(new Date(value));
}

function kindLabel(kind: string) {
  return kind === "project_confirmation" ? "Confirmation par projet" : "Modification de planning";
}

function projectBatchMessageLabel(message: CommunicationBatch["messages"][number]) {
  const projectNumber = message.project_number?.trim();
  return projectNumber ? `Projet ${projectNumber}` : "Projet non identifié";
}

function triggerBrowserDownload(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 0);
}

type DraftState = ProjectCommunicationReview & {
  source: ProjectCommunicationDraft;
  htmlPreview: string | null;
  htmlPreviewStale: boolean;
  htmlPreviewBusy: boolean;
};

function projectCommunicationReview(draft: DraftState): ProjectCommunicationReview {
  return {
    message_key: draft.message_key,
    include: draft.include,
    subject: draft.subject,
    body: draft.body,
  };
}
type ReviewState = {
  preview: ProjectCommunicationPreview | null;
  drafts: DraftState[];
};

export function reconcilePreviewReview(current: ReviewState, row: ProjectCommunicationPreview): ReviewState {
  const previousPreview = current.preview;
  const previous = previousPreview?.week_start === row.week_start
    && previousPreview.snapshot_fingerprint === row.snapshot_fingerprint
    && previousPreview.mode === row.mode
    && (
      row.mode === "project_confirmation"
      || previousPreview.baseline_fingerprint === row.baseline_fingerprint
    )
    && previousPreview.add_generator_cc === row.add_generator_cc
    && previousPreview.generator_identity_fingerprint === row.generator_identity_fingerprint
    ? new Map(current.drafts.map((draft) => [draft.message_key, draft] as const))
    : new Map<string, DraftState>();
  return {
    preview: row,
    drafts: row.drafts.map((draft) => {
      const review = previous.get(draft.message_key);
      const body = review?.body ?? draft.body;
      const usesSourceBody = body === draft.body;
      const reviewedHtmlIsCurrent = review && !review.htmlPreviewStale && review.htmlPreview !== null;
      return {
        message_key: draft.message_key,
        include: review?.include ?? true,
        subject: review?.subject ?? draft.subject,
        body,
        source: draft,
        htmlPreview: usesSourceBody ? draft.body_html : reviewedHtmlIsCurrent ? review.htmlPreview : null,
        htmlPreviewStale: !usesSourceBody && !reviewedHtmlIsCurrent,
        htmlPreviewBusy: false,
      };
    }),
  };
}

// The selected calendar date is navigation state; the backend groups dates by Monday.
type WeekSelection = { date: string; canonicalWeek: string };
function weekSelection(date: string): WeekSelection {
  return { date, canonicalWeek: date ? toIsoDate(startOfWeek(parseIsoDate(date))) : date };
}
type ActionOwner = { selection: WeekSelection };

type BatchAction = "approve" | "create-drafts" | "send-smtp" | "cancel" | "mark-communicated";

export default function CommunicationsPage() {
  const [weekStart, setWeekStart] = useState(nextMondayIso);
  // A new selection identity is allocated even when navigation returns to the same date.
  const selection = useRef<WeekSelection>(weekSelection(weekStart));
  const batchRequest = useRef<object | null>(null);
  const mounted = useRef(false);
  const actionOwner = useRef<ActionOwner | null>(null);
  const [preparing, setPreparing] = useState(false);
  const [batches, setBatches] = useState<CommunicationBatch[]>([]);
  const [{ preview, drafts }, setReview] = useState<ReviewState>({ preview: null, drafts: [] });
  const previewGeneration = useRef(0);
  const reviewGeneration = useRef(0);
  const htmlRequests = useRef(new Map<string, object>());
  const [previewBusy, setPreviewBusy] = useState(false);
  function setDrafts(update: (rows: DraftState[]) => DraftState[]) {
    setReview((current) => ({ ...current, drafts: update(current.drafts) }));
  }
  function clearReview() {
    ++previewGeneration.current;
    ++reviewGeneration.current;
    htmlRequests.current.clear();
    setPreviewBusy(false);
    setReview({ preview: null, drafts: [] });
  }
  const [addGeneratorCc, setAddGeneratorCc] = useState(false);
  const [actionBusy, setBusy] = useState(false);
  const busy = actionBusy || previewBusy;
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const selectedCount = useMemo(
    () => drafts.filter((draft) => draft.include).length,
    [drafts],
  );
  const hasBlockingDraft = useMemo(
    () => drafts.some((draft) => draft.include && !draft.source.approvable),
    [drafts],
  );

  const hasStaleHtmlPreview = useMemo(
    () => drafts.some((draft) => draft.include && draft.htmlPreviewStale),
    [drafts],
  );
  const hasProjectBatch = batches.some(
    (batch) => batch.model_version === "project_v2",
  );
  const hasCommunicatedBaseline = preview?.has_communicated_baseline ?? batches.some(
    (batch) => batch.status === "COMMUNICATED" && batch.model_version === "project_v2",
  );

  async function reloadBatches(owner: WeekSelection, fallback = "Impossible de charger les communications.") {
    if (selection.current !== owner) return;
    const request = {};
    batchRequest.current = request;
    const ownsRequest = () => selection.current === owner && batchRequest.current === request;
    try {
      const rows = await listProjectCommunicationBatches(owner.canonicalWeek);
      if (ownsRequest()) setBatches(rows);
    } catch (reason) {
      if (ownsRequest()) setError(reason instanceof Error ? reason.message : fallback);
    }
  }

  function beginAction(isPreparation = false): ActionOwner | null {
    if (actionOwner.current) return null;
    const owner = { selection: selection.current };
    actionOwner.current = owner;
    setBusy(true);
    setPreparing(isPreparation);
    setError(null);
    setNotice(null);
    return owner;
  }

  function ownsAction(owner: ActionOwner) {
    return actionOwner.current === owner && selection.current === owner.selection;
  }

  function finishAction(owner: ActionOwner) {
    // Keep the existing single-action lock across navigation until its holder settles.
    if (actionOwner.current !== owner) return;
    actionOwner.current = null;
    setPreparing(false);
    setBusy(false);
  }

  async function reloadAfterAction(owner: ActionOwner, fallback: string) {
    // A legitimate persisted operation may complete after leaving and returning to
    // its week. Request a fresh list for the *current* selection, never reuse its
    // obsolete response or publish the obsolete operation's notice/review.
    const current = selection.current;
    if (mounted.current && actionOwner.current === owner && current.canonicalWeek === owner.selection.canonicalWeek) {
      await reloadBatches(current, fallback);
    }
  }

  useEffect(() => {
    mounted.current = true;
    const owner = selection.current;
    void reloadBatches(owner);
    return () => {
      mounted.current = false;
      if (selection.current === owner) selection.current = weekSelection(owner.date);
      ++previewGeneration.current;
      ++reviewGeneration.current;
      htmlRequests.current.clear();
    };
  }, [weekStart]);

  async function runPreview(mode: ProjectCommunicationPreview["mode"]) {
    const generation = ++previewGeneration.current;
    setPreviewBusy(true);
    setError(null);
    setNotice(null);
    try {
      const row = await getProjectCommunicationPreview(weekStart, mode, addGeneratorCc);
      if (generation !== previewGeneration.current) return;
      ++reviewGeneration.current;
      htmlRequests.current.clear();
      // Apply the response to the latest review atomically, not the request's captured drafts.
      setReview((current) => reconcilePreviewReview(current, row));
    } catch (reason) {
      if (generation === previewGeneration.current) {
        setError(reason instanceof Error ? reason.message : "Prévisualisation impossible.");
      }
    } finally {
      if (generation === previewGeneration.current) setPreviewBusy(false);
    }
  }

  async function refreshHtmlPreview(current: DraftState) {
    const generation = reviewGeneration.current;
    const key = current.message_key;
    const request = {};
    htmlRequests.current.set(key, request);
    const ownsRequest = () => generation === reviewGeneration.current && htmlRequests.current.get(key) === request;
    setDrafts((rows) => rows.map((row) => (
      row.message_key === key ? { ...row, htmlPreviewBusy: true } : row
    )));
    setError(null);
    try {
      const rendered = await renderProjectCommunicationReviewHtml(current.body);
      if (!ownsRequest()) return;
      setDrafts((rows) => rows.map((row) => (
        row.message_key === key
          ? {
              ...row,
              htmlPreview: row.body === row.source.body ? row.source.body_html : rendered.body_html,
              htmlPreviewStale: row.body !== row.source.body && row.body !== current.body,
              htmlPreviewBusy: false,
            }
          : row
      )));
    } catch (reason) {
      if (!ownsRequest()) return;
      setDrafts((rows) => rows.map((row) => (
        row.message_key === key ? { ...row, htmlPreviewBusy: false } : row
      )));
      setError(
        reason instanceof Error
          ? reason.message
          : "Prévisualisation HTML impossible.",
      );
    } finally {
      if (ownsRequest()) htmlRequests.current.delete(key);
    }
  }

  async function prepare() {
    if (!preview || preview.week_start !== selection.current.canonicalWeek) return;
    const owner = beginAction(true);
    if (!owner) return;
    try {
      await prepareProjectCommunicationBatch(
        preview.week_start,
        preview.snapshot_fingerprint,
        drafts.map(projectCommunicationReview),
        preview.mode,
        preview.mode === "project_planning_change"
          ? preview.baseline_fingerprint
          : null,
        preview.add_generator_cc,
        preview.generator_identity_fingerprint,
      );
      if (ownsAction(owner)) {
        setNotice("Lot projet préparé. Aucun message n’a été envoyé.");
        clearReview();
        setAddGeneratorCc(false);
      }
      await reloadAfterAction(owner, "Préparation impossible.");
    } catch (reason) {
      if (ownsAction(owner)) setError(reason instanceof Error ? reason.message : "Préparation impossible.");
    } finally {
      finishAction(owner);
    }
  }

  async function downloadDraftCopies(batchId: string) {
    const download = await downloadProjectCommunicationDrafts(batchId);
    triggerBrowserDownload(download.blob, download.filename);
    return download.filename;
  }

  async function retryDraftDownload(batch: CommunicationBatch) {
    if (batch.week_start !== selection.current.canonicalWeek) return;
    const owner = beginAction();
    if (!owner) return;
    try {
      const filename = await downloadDraftCopies(batch.id);
      if (ownsAction(owner)) setNotice(
        `Copie des brouillons téléchargée (${filename}) sans recréer de brouillon M365.`,
      );
    } catch (reason) {
      if (ownsAction(owner)) setError(
        reason instanceof Error
          ? `Téléchargement des brouillons impossible : ${reason.message}`
          : "Téléchargement des brouillons impossible.",
      );
    } finally {
      finishAction(owner);
    }
  }

  async function batchAction(batch: CommunicationBatch, action: BatchAction) {
    if (batch.week_start !== selection.current.canonicalWeek) return;
    if (action === "create-drafts") {
      const included = batch.messages.filter((message) => message.included).length;
      const confirmed = window.confirm(
        `Créer ${included} brouillon(s) dans Microsoft 365 ?\n\n` +
        "Aucun courriel ne sera envoyé. Les brouillons devront encore être vérifiés dans Outlook/M365.",
      );
      if (!confirmed) return;
    }
    if (action === "send-smtp") {
      const pending = batch.messages.filter((message) => (
        message.included
        && !message.deliveries.some((delivery) => delivery.provider === "SMTP" && delivery.status === "SENT")
      )).length;
      const confirmed = window.confirm(
        `Envoyer ${pending} courriel(s) maintenant via SMTP ?\n\n`
        + "Cette action est irréversible. Les messages déjà marqués SENT ne seront pas renvoyés.",
      );
      if (!confirmed) return;
    }

    const owner = beginAction();
    if (!owner) return;
    try {
      const updated = await projectCommunicationBatchAction(batch.id, action);
      if (action === "create-drafts") {
        try {
          const filename = await downloadDraftCopies(updated.id);
          if (ownsAction(owner)) setNotice(
            `${updated.drafts_created_count} brouillon(s) M365 créé(s). Copie téléchargée : ${filename}. Aucun courriel n’a été envoyé.`,
          );
        } catch (downloadReason) {
          if (ownsAction(owner)) setNotice(
            `${updated.drafts_created_count} brouillon(s) M365 créé(s). Aucun courriel n’a été envoyé.`,
          );
          if (ownsAction(owner)) setError(
            downloadReason instanceof Error
              ? `Brouillons M365 créés, mais le téléchargement a échoué : ${downloadReason.message}. Utilisez « Télécharger brouillons » pour réessayer sans les recréer.`
              : "Brouillons M365 créés, mais le téléchargement a échoué. Utilisez « Télécharger brouillons » pour réessayer sans les recréer.",
          );
        }
      } else if (ownsAction(owner)) {
        setNotice(
          action === "approve"
            ? "Lot projet approuvé. Aucun message n’a été envoyé."
            : action === "send-smtp"
              ? (() => {
                  const deliveries = updated.messages
                    .filter((message) => message.included)
                    .flatMap((message) => message.deliveries.filter((delivery) => delivery.provider === "SMTP"));
                  const sent = deliveries.filter((delivery) => delivery.status === "SENT").length;
                  const failed = deliveries.filter((delivery) => delivery.status === "FAILED").length;
                  return updated.status === "COMMUNICATED"
                    ? `Envoi SMTP complété : ${sent} message(s) envoyé(s). Le lot est communiqué.`
                    : `Envoi SMTP partiel : ${sent} envoyé(s), ${failed} en échec. Un retry ne renverra pas les messages déjà SENT.`;
                })()
              : action === "mark-communicated"
                ? "Lot projet confirmé comme communiqué."
                : "Lot projet annulé.",
        );
      }
      await reloadAfterAction(owner, "Action impossible.");
    } catch (reason) {
      if (ownsAction(owner)) setError(reason instanceof Error ? reason.message : "Action impossible.");
    } finally {
      finishAction(owner);
    }
  }

  return (
    <section className="communications-page">
      <header className="communications-header">
        <div>
          <span className="eyebrow">Communication par projet</span>
          <h2>Communications de planification</h2>
          <p>
            Un message est préparé par projet : le chargé principal ERP et les co-chargés RP
            effectifs sont en To; les ressources réellement affectées restent en CC.
          </p>
        </div>
        <label>
          Semaine du
          <input
            type="date"
            value={weekStart}
            onChange={(event) => {
              if (event.target.value === selection.current.date) return;
              selection.current = weekSelection(event.target.value);
              batchRequest.current = null;
              clearReview();
              setWeekStart(event.target.value);
              setBatches([]);
              setAddGeneratorCc(false);
              setError(null);
              setNotice(null);
            }}
          />
        </label>
      </header>

      {error && <div className="error-panel"><strong>Erreur</strong><span>{error}</span></div>}
      {notice && <div className="communications-notice">{notice}</div>}

      <section className="communications-card communications-source-card">
        <div>
          <span className="eyebrow">Référentiel métier</span>
          <strong>Destinataires gérés dans Utilisateurs</strong>
        </div>
        <p>
          Les adresses ne sont jamais déduites d’un nom. Corrigez un courriel ou un téléphone dans
          le profil utilisateur correspondant; la prévisualisation signalera toute donnée manquante.
        </p>
      </section>

      <section className="communications-card preview-card">
        <div className="communications-card-heading">
          <div>
            <span className="eyebrow">Planning courant</span>
            <h3>Prévisualisation par projet</h3>
          </div>
          <label className="draft-include">
            <input
              type="checkbox"
              checked={addGeneratorCc}
              disabled={busy}
              onChange={(event) => {
                setAddGeneratorCc(event.target.checked);
                clearReview();
              }}
            />
            <span>M'ajouter en CC dans les communications</span>
          </label>
          <div className="communications-preview-actions">
            <button
              type="button"
              disabled={busy}
              onClick={() => void runPreview("project_confirmation")}
            >
              Générer la prévisualisation
            </button>
            <button
              type="button"
              className="secondary"
              disabled={busy || !hasCommunicatedBaseline}
              onClick={() => void runPreview("project_planning_change")}
            >
              Générer uniquement les modifications
            </button>
            {!hasCommunicatedBaseline && (
              <small>
                {hasProjectBatch
                  ? "Un lot existe pour cette semaine, mais aucune communication de référence n’est encore entièrement communiquée."
                  : "Aucune communication de référence n’existe encore pour cette semaine."}
              </small>
            )}
          </div>
        </div>

        {!preview ? (
          <p className="communications-empty">Aucune prévisualisation générée.</p>
        ) : (
          <>
            <div className="preview-summary">
              <strong>{kindLabel(preview.mode)}</strong>
              <span>{preview.drafts.length} projet(s) à communiquer</span>
              <span>{selectedCount}/{drafts.length} courriel(s) sélectionné(s)</span>
              <span>
                {preview.has_communicated_baseline
                  ? "Snapshot communiqué trouvé"
                  : "Première communication de cette semaine"}
              </span>
            </div>

            {drafts.length === 0 ? (
              <p className="communications-empty">
                {preview.mode === "project_planning_change"
                  ? "Aucune modification depuis la dernière communication pour cette semaine."
                  : "Aucun projet à communiquer pour cette version du planning."}
              </p>
            ) : (
              <div className="draft-list">
                {drafts.map((draft) => {
                  const source = draft.source;
                  const blocking = source.diagnostics.filter((row) => row.severity === "BLOCKING");
                  const warnings = source.diagnostics.filter((row) => row.severity === "WARNING");
                  const toRecipients = source.to_recipients.length > 0
                    ? source.to_recipients
                    : [source.to_recipient];
                  return (
                    <article
                      className={`draft-card ${!draft.include ? "is-excluded" : source.approvable ? "" : "is-blocked"}`}
                      key={source.message_key}
                      data-message-key={source.message_key}
                    >
                      <div className="draft-heading">
                        <div>
                          <strong>Projet {source.project_number}</strong>
                          <small>{source.message_key}</small>
                        </div>
                        <label className="draft-include">
                          <input
                            type="checkbox"
                            checked={draft.include}
                            disabled={preparing}
                            onChange={(event) => {
                              const include = event.target.checked;
                              setDrafts((rows) => rows.map((row) =>
                                row.message_key === draft.message_key ? { ...row, include } : row
                              ));
                            }}
                          />
                          <span>Inclure le courriel du projet {source.project_number}</span>
                        </label>
                        <span className={!draft.include ? "draft-excluded" : source.approvable ? "draft-ready" : "draft-blocked"}>
                          {!draft.include ? "Exclu du lot" : source.approvable ? "Prêt à préparer" : "Destinataire bloquant"}
                        </span>
                      </div>

                      <div className="draft-recipients">
                        <div>
                          <span>To</span>
                          <div className="recipient-chips">
                            {toRecipients.map((recipient) => (
                              <span
                                key={
                                  recipient.contact_id
                                  ?? recipient.user_id
                                  ?? recipient.email
                                  ?? recipient.display_name
                                }
                                className={recipient.email ? "" : "recipient-missing"}
                              >
                                {resourceDisplayName(recipient.display_name)} · {recipient.email ?? "Courriel manquant"}
                              </span>
                            ))}
                          </div>
                        </div>
                        <div>
                          <span>CC</span>
                          <div className="recipient-chips">
                            {source.cc_recipients.length === 0 ? (
                              <small>Aucune ressource avec courriel explicite</small>
                            ) : source.cc_recipients.map((recipient) => (
                              <span key={recipient.email ?? recipient.contact_id ?? recipient.display_name}>
                                {resourceDisplayName(recipient.display_name)} · {recipient.email}
                              </span>
                            ))}
                          </div>
                        </div>
                      </div>

                      {(blocking.length > 0 || warnings.length > 0) && (
                        <div className="draft-diagnostics" aria-label={`Diagnostics ${source.project_number}`}>
                          {blocking.map((diagnostic) => (
                            <div className="diagnostic-blocking" key={`${diagnostic.code}:${diagnostic.entity_id}`}>
                              <strong>Blocage</strong>
                              <span>{diagnostic.message}</span>
                            </div>
                          ))}
                          {warnings.map((diagnostic) => (
                            <div className="diagnostic-warning" key={`${diagnostic.code}:${diagnostic.entity_id}`}>
                              <strong>Anomalie</strong>
                              <span>{diagnostic.message}</span>
                            </div>
                          ))}
                        </div>
                      )}

                      <label className="draft-field">
                        <span>Sujet</span>
                        <input
                          className="draft-subject"
                          value={draft.subject}
                          disabled={preparing || !draft.include}
                          onChange={(event) => {
                            const subject = event.target.value;
                            setDrafts((rows) => rows.map((row) =>
                              row.message_key === draft.message_key ? { ...row, subject } : row
                            ));
                          }}
                        />
                      </label>
                      <label className="draft-field">
                        <span>Corps du message</span>
                        <textarea
                          rows={11}
                          value={draft.body}
                          disabled={preparing || !draft.include}
                          onChange={(event) => {
                            const body = event.target.value;
                            setDrafts((rows) => rows.map((row) =>
                              row.message_key === draft.message_key
                                ? {
                                    ...row,
                                    body,
                                    htmlPreview: body === row.source.body
                                      ? row.source.body_html
                                      : row.htmlPreview,
                                    htmlPreviewStale: body !== row.source.body,
                                  }
                                : row
                            ));
                          }}
                        />
                      </label>
                      <section className="draft-html-preview-panel">
                        <div className="draft-html-preview-heading">
                          <div>
                            <span>Aperçu HTML envoyé</span>
                            <small>Rendu généré par le serveur; le HTML n'est pas éditable dans le navigateur.</small>
                          </div>
                          <button
                            type="button"
                            className="secondary"
                            disabled={preparing || !draft.include || draft.htmlPreviewBusy || !draft.htmlPreviewStale}
                            onClick={() => void refreshHtmlPreview(draft)}
                          >
                            {draft.htmlPreviewBusy ? "Actualisation…" : "Actualiser l’aperçu HTML"}
                          </button>
                        </div>
                        {draft.htmlPreviewStale ? (
                          <p className="draft-html-preview-stale">
                            Le texte a changé. Actualisez l’aperçu HTML avant de préparer le lot.
                          </p>
                        ) : draft.htmlPreview ? (
                          <div
                            className="draft-html-preview"
                            data-testid="project-html-preview"
                            dangerouslySetInnerHTML={{ __html: draft.htmlPreview }}
                          />
                        ) : (
                          <p className="draft-html-preview-stale">
                            Aucun rendu HTML généré pour ce message.
                          </p>
                        )}
                      </section>
                    </article>
                  );
                })}
              </div>
            )}

            <div className="communications-actions">
              <button
                type="button"
                disabled={
                  busy
                  || selectedCount === 0
                  || hasBlockingDraft
                  || hasStaleHtmlPreview
                }
                onClick={() => void prepare()}
              >
                Préparer le lot
              </button>
              <small>
                {selectedCount === 0
                  ? "Sélectionnez au moins un courriel pour préparer le lot."
                  : hasBlockingDraft
                    ? "Un courriel sélectionné contient un blocage de destinataire."
                    : hasStaleHtmlPreview
                      ? "Actualisez l’aperçu HTML des messages modifiés avant de préparer le lot."
                      : "Cette action persiste la révision. Elle n’envoie rien."}
              </small>
            </div>
          </>
        )}
      </section>

      <section className="communications-card batches-card">
        <div className="communications-card-heading">
          <div>
            <span className="eyebrow">Audit SQL</span>
            <h3>Lots projet de la semaine</h3>
          </div>
          <span>{batches.length} lot(s)</span>
        </div>

        {batches.length === 0 ? (
          <p className="communications-empty">Aucun lot projet préparé pour cette semaine.</p>
        ) : (
          <div className="batch-list">
            {batches.map((batch) => {
              const included = batch.messages.filter((message) => message.included).length;
              return (
                <article className={`batch-row status-${batch.status.toLowerCase()}`} key={batch.id}>
                  <div className="batch-summary">
                    <strong>{kindLabel(batch.kind)}</strong>
                    <span>{batch.status} · {included}/{batch.messages.length} projet(s) inclus</span>
                    <small>Préparé {formatDateTime(batch.prepared_at)} par {batch.prepared_by ?? "—"}</small>
                    {batch.drafts_created_at && (
                      <small>
                        Brouillons M365 : {batch.drafts_created_count} créé(s) {formatDateTime(batch.drafts_created_at)}
                        {batch.drafts_created_by ? ` par ${batch.drafts_created_by}` : ""}
                      </small>
                    )}
                    {batch.stale && <small className="stale-label">Le planning a changé depuis ce lot.</small>}
                    <div className="batch-message-list">
                      {batch.messages.map((message) => (
                        <div key={message.id} className={message.included ? "" : "is-excluded"}>
                          <strong>
                            {projectBatchMessageLabel(message)}
                            {!message.included && " · Exclu du lot"}
                          </strong>
                          <span>Sujet : {message.subject}</span>
                          <span>
                            To : {
                              message.to_emails.length > 0
                                ? message.to_emails.join(", ")
                                : message.recipient_email ?? "courriel manquant"
                            }
                          </span>
                          <span>
                            CC : {message.cc_emails.length > 0 ? message.cc_emails.join(", ") : "—"}
                          </span>
                          {message.deliveries
                            .filter((delivery) => delivery.provider === "SMTP")
                            .map((delivery) => (
                              <span
                                key={delivery.id}
                                className={`delivery-status delivery-${delivery.status.toLowerCase()}`}
                              >
                                SMTP : {delivery.status}
                                {delivery.attempt_count > 0 ? ` · tentative ${delivery.attempt_count}` : ""}
                                {delivery.error_detail ? ` · ${delivery.error_detail}` : ""}
                              </span>
                            ))}
                        </div>
                      ))}
                    </div>
                  </div>
                  <div className="batch-actions">
                    {batch.status === "PREPARED" && (
                      <button
                        type="button"
                        disabled={busy || batch.stale}
                        onClick={() => void batchAction(batch, "approve")}
                      >
                        Approuver
                      </button>
                    )}
                    {(batch.status === "PREPARED" || batch.status === "APPROVED") && (
                      <button
                        type="button"
                        className="secondary"
                        disabled={busy}
                        onClick={() => void batchAction(batch, "cancel")}
                      >
                        Annuler
                      </button>
                    )}
                    {batch.status === "APPROVED" && !batch.drafts_created_at && (
                      <button
                        type="button"
                        disabled={busy || batch.stale}
                        onClick={() => void batchAction(batch, "create-drafts")}
                      >
                        Créer brouillons M365
                      </button>
                    )}
                    {batch.drafts_created_at && (
                      <button
                        type="button"
                        className="secondary"
                        disabled={busy}
                        onClick={() => void retryDraftDownload(batch)}
                      >
                        Télécharger brouillons
                      </button>
                    )}
                    {batch.status === "APPROVED" && (
                      <button
                        type="button"
                        className="smtp-send-button"
                        disabled={busy || batch.stale}
                        onClick={() => void batchAction(batch, "send-smtp")}
                      >
                        Envoyer par SMTP
                      </button>
                    )}
                    {batch.status === "APPROVED" && (
                      <button
                        type="button"
                        disabled={busy || batch.stale}
                        onClick={() => void batchAction(batch, "mark-communicated")}
                      >
                        Confirmer communiqué
                      </button>
                    )}
                  </div>
                </article>
              );
            })}
          </div>
        )}

        <p className="communications-help">
          « Créer brouillons M365 » crée seulement des brouillons puis télécharge leur copie .eml
          ou ZIP. « Télécharger brouillons » permet de reprendre seulement le téléchargement, sans
          recréer de draft Graph. « Envoyer par SMTP » reste une action séparée et irréversible.
        </p>
      </section>
    </section>
  );
}
