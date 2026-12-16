import { resourceDisplayName } from "./resourceLabels";
import { useEffect, useMemo, useRef, useState } from "react";

import { createClientId } from "./clientId";
import {
  ApiError,
  AssetPlanningDiagnosticReadModel,
  AssetRequirementPlanningReadModel,
  PlanningSnapshotReadModel,
} from "./api";
import {
  AssetOperatorCandidate,
  addAssetUnavailability,
  getAssetOperatorCandidates,
  getAssetRequirementReservationCandidates,
  releaseProjectDirectReservation,
  releaseResourcePeriodReservation,
  releaseSegmentReservation,
  removeAssetUnavailability,
  reserveAssetRequirement,
  setAssetRequirementOperator,
  updateProjectDirectReservation,
  updateResourcePeriodReservation,
  updateSegmentReservation,
} from "./assetApi";
import DirectAssetReservationForm from "./DirectAssetReservationForm";
import AssetUnitOccupancyPanel from "./AssetUnitOccupancyPanel";

const STALE_CODES = new Set([
  "planning_version_conflict",
  "planning_version_stale",
]);

function mutationKey() {
  return createClientId();
}

function messageFromError(reason: unknown) {
  if (reason instanceof ApiError) {
    return `${reason.message}${reason.code ? ` (${reason.code})` : ""}`;
  }
  return reason instanceof Error ? reason.message : "Action impossible.";
}

function diagnosticTone(code: string) {
  if (code.includes("UNASSIGNED") || code.includes("NOT_SELECTED")) return "warning";
  return "danger";
}

function normalizeSearchText(value: string | null | undefined) {
  return String(value ?? "")
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLocaleLowerCase("fr-CA")
    .trim();
}

const QUALIFICATION_LABELS: Record<string, string> = {
  SATISFIED: "Qualification satisfaite",
  MISSING_OPERATOR: "Qualification manquante",
  SKILL_MISMATCH: "Compétence non conforme",
  NO_OVERLAP: "Aucun chevauchement",
};

function AssetRequirementDetail({
  requirement,
  snapshot,
  canManage,
  busy,
  onReserve,
  onOperator,
  onOpenDemand,
}: {
  requirement: AssetRequirementPlanningReadModel;
  snapshot: PlanningSnapshotReadModel;
  canManage: boolean;
  busy: boolean;
  onReserve: (
    requirement: AssetRequirementPlanningReadModel,
    assetId: string | null,
    startDate: string | null,
    endDate: string | null,
  ) => void;
  onOperator: (requirement: AssetRequirementPlanningReadModel, resourceId: string | null) => void;
  onOpenDemand?: (demandNumber: string) => void;
}) {
  const isRequest = requirement.origin === "REQUEST";
  const isProjectDirect = requirement.origin === "PROJECT_DIRECT";
  const isResourcePeriod = requirement.origin === "RESOURCE_PERIOD";
  const isContinuous = isResourcePeriod && requirement.resource_period_mode === "CONTINUOUS";
  const isSegment = requirement.origin === "SEGMENT";
  const baselineReservationStart = requirement.allocation_start_date ?? requirement.start_date;
  const baselineReservationEnd = isRequest
    ? requirement.allocation_end_date ?? requirement.start_date
    : requirement.allocation_end_date ?? requirement.end_date ?? "";
  const [selected, setSelected] = useState(requirement.asset_id ?? "");
  const [reservationStart, setReservationStart] = useState(baselineReservationStart);
  const [reservationEnd, setReservationEnd] = useState(baselineReservationEnd);
  const [eligibleAssetIds, setEligibleAssetIds] = useState(requirement.eligible_asset_ids);
  const [eligibilityLoading, setEligibilityLoading] = useState(false);
  const [eligibilityError, setEligibilityError] = useState("");
  const [operatorSelected, setOperatorSelected] = useState(requirement.operator_resource_id ?? "");
  const [operatorCandidates, setOperatorCandidates] = useState<AssetOperatorCandidate[]>([]);
  const [candidateError, setCandidateError] = useState("");
  const eligibleAssetIdSet = useMemo(
    () => new Set(eligibleAssetIds),
    [eligibleAssetIds],
  );
  const compatible = snapshot.assets.filter((asset) => (
    asset.asset_type_id === requirement.asset_type_id
    && (
      isRequest
        ? eligibleAssetIdSet.has(asset.id) || asset.id === requirement.asset_id
        : asset.active || asset.id === requirement.asset_id
    )
  ));
  const freshCandidateCount = snapshot.assets.filter((asset) => (
    asset.active
    && asset.asset_type_id === requirement.asset_type_id
    && (!isRequest || eligibleAssetIdSet.has(asset.id))
  )).length;

  useEffect(() => {
    // A new eligibility response does not create a new reservation draft.
    setSelected(requirement.asset_id ?? "");
    setReservationStart(baselineReservationStart);
    setReservationEnd(baselineReservationEnd);
  }, [
    requirement.requirement_id,
    requirement.allocation_id,
    requirement.asset_id,
    requirement.asset_type_id,
    requirement.allocation_start_date,
    requirement.allocation_end_date,
    requirement.start_date,
    requirement.end_date,
    requirement.origin,
    baselineReservationStart,
    baselineReservationEnd,
  ]);

  useEffect(() => {
    if (!isRequest) return undefined;
    function applyEligibility(ids: string[]) {
      setEligibleAssetIds(ids);
      setSelected((current) => (
        current && current !== requirement.asset_id && !ids.includes(current) ? "" : current
      ));
    }

    if (
      reservationStart === baselineReservationStart
      && reservationEnd === baselineReservationEnd
    ) {
      applyEligibility(requirement.eligible_asset_ids);
      setEligibilityLoading(false);
      setEligibilityError("");
      return undefined;
    }
    if (
      !reservationStart
      || !reservationEnd
      || reservationStart > reservationEnd
      || reservationStart < requirement.start_date
      || (requirement.end_date != null && reservationEnd > requirement.end_date)
    ) {
      setEligibilityLoading(false);
      setEligibilityError("Fenêtre de réservation invalide.");
      return undefined;
    }

    const controller = new AbortController();
    setEligibilityLoading(true);
    setEligibilityError("");
    void getAssetRequirementReservationCandidates(
      requirement.requirement_id,
      reservationStart,
      reservationEnd,
      controller.signal,
    )
      .then((payload) => {
        if (!controller.signal.aborted) applyEligibility(payload.eligible_asset_ids);
      })
      .catch((reason: unknown) => {
        if (!controller.signal.aborted) {
          setEligibilityError(messageFromError(reason));
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) setEligibilityLoading(false);
      });
    return () => controller.abort();
  }, [
    isRequest,
    requirement.requirement_id,
    requirement.asset_id,
    requirement.asset_type_id,
    requirement.start_date,
    requirement.end_date,
    requirement.eligible_asset_ids,
    reservationStart,
    reservationEnd,
    baselineReservationStart,
    baselineReservationEnd,
  ]);

  useEffect(() => {
    setOperatorSelected(requirement.operator_resource_id ?? "");
    if (
      !requirement.asset_id
      || !["REQUEST", "PROJECT_DIRECT", "SEGMENT"].includes(requirement.origin)
    ) {
      setOperatorCandidates([]);
      setCandidateError("");
      return undefined;
    }
    const controller = new AbortController();
    setCandidateError("");
    void getAssetOperatorCandidates(requirement.requirement_id, controller.signal)
      .then((payload) => setOperatorCandidates(payload.candidates))
      .catch((reason: unknown) => {
        if (!controller.signal.aborted) setCandidateError(messageFromError(reason));
      });
    return () => controller.abort();
  }, [
    requirement.requirement_id,
    requirement.asset_id,
    requirement.operator_resource_id,
    requirement.qualification_state,
    requirement.required_competency_ids,
  ]);

  const reservationChanged = selected !== (requirement.asset_id ?? "")
    || (
      Boolean(selected)
      && (
        reservationStart !== (requirement.allocation_start_date ?? "")
        || reservationEnd !== (requirement.allocation_end_date ?? "")
      )
    );
  const datesReady = !selected || Boolean(reservationStart && reservationEnd);
  const selectedEligible = (
    !isRequest
    || !selected
    || eligibleAssetIdSet.has(selected)
  );
  const operatorEditable = isRequest || isProjectDirect || isSegment;
  const contextLabel = isProjectDirect
    ? `Projet ${requirement.project_number ?? requirement.project_id ?? "inconnu"}`
    : isResourcePeriod
      ? `${resourceDisplayName(requirement.operator_resource_name) || requirement.context_resource_id || "Ressource"} · ${requirement.project_number ?? "sans projet"}`
      : isSegment
        ? `Segment ${requirement.segment_reference ?? requirement.resource_requirement_id ?? "inconnu"} · ${requirement.project_number ?? "projet inconnu"}`
        : [requirement.demand_number, requirement.project_number].filter(Boolean).join(" · ");

  return (
    <article className="asset-requirement-card" data-requirement-id={requirement.requirement_id}>
      <div className="asset-requirement-heading">
        <div>
          <span>{contextLabel}</span>
          <strong>{requirement.asset_type_code} — {requirement.asset_type_label}</strong>
          <small>
            {isRequest ? "Fenêtre autorisée" : isSegment ? "Fenêtre segment" : "Période directe"} {requirement.start_date} → {requirement.end_date ?? "sans fin"}
          </small>
        </div>
        <span className={requirement.asset_id ? "asset-status is-assigned" : "asset-status"}>
          {requirement.asset_id ? "Réservé" : "À réserver"}
        </span>
      </div>

      {isRequest && requirement.demand_number && onOpenDemand && (
        <button
          type="button"
          className="text-button"
          onClick={() => onOpenDemand(requirement.demand_number!)}
        >
          Ouvrir la demande source
        </button>
      )}

      {requirement.usage_hours != null && (
        <small className="asset-usage-budget">
          Budget d’usage {requirement.usage_hours} h — distinct des dates d’occupation physique.
        </small>
      )}

      <div className="asset-reservation-controls">
        <label>
          <span>Unité</span>
          <select
            value={selected}
            onChange={(event) => setSelected(event.target.value)}
            disabled={!canManage || busy || isContinuous}
            aria-label={`Unité pour ${requirement.asset_type_label} ${requirement.demand_number}`}
          >
            <option value="">
              {isRequest && !requirement.asset_id && freshCandidateCount === 0
                ? "Aucune unité disponible pour cette période."
                : "Aucune réservation"}
            </option>
            {compatible.map((asset) => (
              <option value={asset.id} key={asset.id}>
                {asset.code} — {asset.label}{asset.active ? "" : " — inactive"}
              </option>
            ))}
          </select>
        </label>
        {isRequest && freshCandidateCount === 0 && (
          <small className="asset-usage-budget">
            Aucune unité disponible pour cette période.
          </small>
        )}
        {isRequest && eligibilityLoading && (
          <small className="asset-usage-budget">Actualisation des unités disponibles…</small>
        )}
        {isRequest && eligibilityError && (
          <small role="alert">{eligibilityError}</small>
        )}
        {isRequest && selected && !selectedEligible && (
          <small className="asset-usage-budget">
            L’unité actuellement affichée n’est pas disponible pour cette nouvelle période.
          </small>
        )}
        {selected && (
          <>
            <label>
              <span>Date début réelle</span>
              <input
                type="date"
                min={isRequest || isSegment ? requirement.start_date : undefined}
                max={isRequest || isSegment ? requirement.end_date ?? undefined : undefined}
                value={reservationStart}
                onChange={(event) => setReservationStart(event.target.value)}
                disabled={!canManage || busy || isContinuous}
                aria-label={`Date début réelle pour ${requirement.asset_type_label} ${requirement.demand_number}`}
              />
            </label>
            <label>
              <span>Date fin réelle</span>
              <input
                type="date"
                min={isRequest || isSegment ? requirement.start_date : undefined}
                max={isRequest || isSegment ? requirement.end_date ?? undefined : undefined}
                value={reservationEnd}
                onChange={(event) => setReservationEnd(event.target.value)}
                disabled={!canManage || busy || isContinuous}
                aria-label={`Date fin réelle pour ${requirement.asset_type_label} ${requirement.demand_number}`}
              />
            </label>
          </>
        )}
        {isContinuous && (
          <small className="asset-usage-budget">
            Attribution continue — gérer la révocation, le transfert ou la replanification depuis le profil Ressource.
          </small>
        )}
        <button
          type="button"
          className="secondary-button"
          disabled={
            !canManage
            || busy
            || isContinuous
            || !reservationChanged
            || !datesReady
            || (isRequest && (eligibilityLoading || Boolean(eligibilityError) || !selectedEligible))
          }
          onClick={() => onReserve(
            requirement,
            selected || null,
            selected ? reservationStart : null,
            selected ? reservationEnd : null,
          )}
        >
          {busy ? "Enregistrement…" : selected ? "Enregistrer la réservation" : "Libérer"}
        </button>
      </div>

      {requirement.asset_id && (
        <div className="asset-current-allocation">
          <strong>{requirement.asset_code} — {requirement.asset_label}</strong>
          <span>
            <b>Dates réservées</b>{" "}
            {requirement.allocation_start_date} → {requirement.allocation_end_date}
            {requirement.allocation_locked ? " · décision manuelle verrouillée" : ""}
          </span>
        </div>
      )}

      {requirement.asset_id && operatorEditable && (
        <div className="asset-current-allocation asset-qualification">
          <strong>
            {QUALIFICATION_LABELS[requirement.qualification_state] ?? requirement.qualification_state}
          </strong>
          <span>
            {requirement.required_competency_ids.length > 0
              ? `Prérequis : ${requirement.required_competency_names.join(", ")}`
              : isProjectDirect
                ? "Aucune compétence obligatoire; l’opérateur reste facultatif dans le contexte projet."
                : isSegment
                  ? "Aucune compétence obligatoire; l’opérateur reste facultatif dans le contexte segment."
                  : "Aucune compétence obligatoire; l’opérateur reste associable dans le contexte REQUEST."}
          </span>
          <div className="asset-reservation-controls">
            <label>
              <span>Opérateur</span>
              <select
                value={operatorSelected}
                onChange={(event) => setOperatorSelected(event.target.value)}
                disabled={!canManage || busy}
                aria-label={`Opérateur pour ${requirement.asset_type_label} ${requirement.demand_number}`}
              >
                <option value="">Aucun opérateur</option>
                {requirement.operator_resource_id
                  && !operatorCandidates.some((row) => row.resource_id === requirement.operator_resource_id) && (
                  <option value={requirement.operator_resource_id}>
                    {resourceDisplayName(requirement.operator_resource_name) || requirement.operator_resource_id} — non admissible actuellement
                  </option>
                )}
                {operatorCandidates.map((candidate) => (
                  <option value={candidate.resource_id} key={candidate.resource_id}>
                    {resourceDisplayName(candidate.resource_name)}
                  </option>
                ))}
              </select>
            </label>
            <button
              type="button"
              className="secondary-button"
              disabled={
                !canManage
                || busy
                || operatorSelected === (requirement.operator_resource_id ?? "")
              }
              onClick={() => onOperator(requirement, operatorSelected || null)}
            >
              Enregistrer l’opérateur
            </button>
          </div>
          {candidateError && <small role="alert">{candidateError}</small>}
        </div>
      )}
      {requirement.asset_id && isResourcePeriod && (
        <div className="asset-current-allocation asset-qualification">
          <strong>Ressource bénéficiaire et opérateur</strong>
          <span>{resourceDisplayName(requirement.operator_resource_name) || requirement.context_resource_id}</span>
          <small>La ressource de contexte reste obligatoirement l’opérateur sur toute la période.</small>
        </div>
      )}
    </article>
  );
}

export default function AssetPlanningPanel({
  snapshot,
  canManage,
  onRefresh,
  onOpenDemand,
}: {
  snapshot: PlanningSnapshotReadModel;
  canManage: boolean;
  onRefresh: () => void;
  onOpenDemand?: (demandNumber: string) => void;
}) {
  const [busy, setBusy] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<{ tone: "info" | "success" | "error"; message: string } | null>(null);
  const [unavailableAssetId, setUnavailableAssetId] = useState("");
  const [unavailableStart, setUnavailableStart] = useState(snapshot.start);
  const [unavailableEnd, setUnavailableEnd] = useState(snapshot.end);
  const [unavailableReason, setUnavailableReason] = useState("");
  const [approvedRequirementsExpanded, setApprovedRequirementsExpanded] = useState(true);
  const [approvedSearch, setApprovedSearch] = useState("");
  const [approvedStatusFilter, setApprovedStatusFilter] = useState<"unreserved" | "reserved" | null>(null);
  const [selectedRequirementId, setSelectedRequirementId] = useState<string | null>(null);
  const retryKeys = useRef(new Map<string, string>());

  const assetsById = useMemo(
    () => new Map(snapshot.assets.map((row) => [row.id, row])),
    [snapshot.assets],
  );
  const projectNameByNumber = useMemo(() => {
    const names = new Map<string, string>();
    snapshot.demands.forEach((demand) => {
      if (demand.project_number && demand.project_name && !names.has(demand.project_number)) {
        names.set(demand.project_number, demand.project_name);
      }
    });
    return names;
  }, [snapshot.demands]);
  const searchedRequirements = useMemo(() => {
    const query = normalizeSearchText(approvedSearch);
    if (!query) return snapshot.asset_requirements;
    return snapshot.asset_requirements.filter((requirement) => {
      const projectName = requirement.project_number
        ? projectNameByNumber.get(requirement.project_number)
        : null;
      return [
        requirement.project_number,
        projectName,
        requirement.demand_number,
        requirement.asset_type_code,
        requirement.asset_type_label,
      ].some((value) => normalizeSearchText(value).includes(query));
    });
  }, [snapshot.asset_requirements, approvedSearch, projectNameByNumber]);
  const searchedUnreservedCount = useMemo(
    () => searchedRequirements.filter((row) => !row.asset_id).length,
    [searchedRequirements],
  );
  const searchedReservedCount = searchedRequirements.length - searchedUnreservedCount;
  const visibleApprovedRequirements = useMemo(
    () => searchedRequirements.filter((row) => (
      approvedStatusFilter === "unreserved"
        ? !row.asset_id
        : approvedStatusFilter === "reserved"
          ? Boolean(row.asset_id)
          : true
    )),
    [searchedRequirements, approvedStatusFilter],
  );
  const selectedRequirement = useMemo(
    () => visibleApprovedRequirements.find((row) => row.requirement_id === selectedRequirementId) ?? null,
    [visibleApprovedRequirements, selectedRequirementId],
  );

  useEffect(() => {
    if (
      selectedRequirementId
      && !visibleApprovedRequirements.some((row) => row.requirement_id === selectedRequirementId)
    ) {
      setSelectedRequirementId(null);
    }
  }, [selectedRequirementId, visibleApprovedRequirements]);

  async function reserve(
    requirement: AssetRequirementPlanningReadModel,
    assetId: string | null,
    startDate: string | null,
    endDate: string | null,
  ) {
    if (busy) return;
    const fingerprint = [
      requirement.requirement_id,
      assetId ?? "release",
      startDate ?? "none",
      endDate ?? "none",
      snapshot.planning_version,
    ].join("|");
    const key = retryKeys.current.get(fingerprint) ?? mutationKey();
    retryKeys.current.set(fingerprint, key);
    setBusy(`reserve:${requirement.requirement_id}`);
    setFeedback(null);
    try {
      if (requirement.origin === "PROJECT_DIRECT") {
        if (assetId) {
          await updateProjectDirectReservation(
            requirement.requirement_id,
            {
              asset_id: assetId,
              start_date: startDate!,
              end_date: endDate!,
              operator_resource_id: requirement.operator_resource_id,
              expected_planning_version: snapshot.planning_version,
            },
            key,
          );
        } else {
          await releaseProjectDirectReservation(
            requirement.requirement_id,
            snapshot.planning_version,
            key,
          );
        }
      } else if (requirement.origin === "RESOURCE_PERIOD") {
        if (assetId) {
          await updateResourcePeriodReservation(
            requirement.requirement_id,
            {
              asset_id: assetId,
              start_date: startDate!,
              end_date: endDate!,
              expected_planning_version: snapshot.planning_version,
            },
            key,
          );
        } else {
          await releaseResourcePeriodReservation(
            requirement.requirement_id,
            snapshot.planning_version,
            key,
          );
        }
      } else if (requirement.origin === "SEGMENT") {
        if (assetId) {
          await updateSegmentReservation(
            requirement.requirement_id,
            {
              asset_id: assetId,
              start_date: startDate!,
              end_date: endDate!,
              operator_resource_id: requirement.operator_resource_id,
              expected_planning_version: snapshot.planning_version,
            },
            key,
          );
        } else {
          await releaseSegmentReservation(
            requirement.requirement_id,
            snapshot.planning_version,
            key,
          );
        }
      } else {
        await reserveAssetRequirement(
          requirement.requirement_id,
          {
            asset_id: assetId,
            start_date: assetId ? startDate : null,
            end_date: assetId ? endDate : null,
            expected_planning_version: snapshot.planning_version,
          },
          key,
        );
      }
      retryKeys.current.delete(fingerprint);
      setFeedback({
        tone: "success",
        message: assetId
          ? "Réservation enregistrée. Le planning partagé a été actualisé."
          : "Réservation libérée. Le planning partagé a été actualisé.",
      });
      onRefresh();
    } catch (reason: unknown) {
      if (reason instanceof ApiError && reason.code && STALE_CODES.has(reason.code)) {
        retryKeys.current.delete(fingerprint);
        setFeedback({
          tone: "info",
          message: "Le planning a changé depuis l’ouverture de cette vue. Le snapshot est actualisé; vérifie la disponibilité puis réessaie.",
        });
        onRefresh();
      } else if (reason instanceof TypeError) {
        setFeedback({
          tone: "info",
          message: "La réponse est incertaine. Réessaie la même réservation : la même clé d’idempotence sera réutilisée.",
        });
      } else {
        retryKeys.current.delete(fingerprint);
        setFeedback({ tone: "error", message: messageFromError(reason) });
      }
    } finally {
      setBusy(null);
    }
  }

  async function assignOperator(
    requirement: AssetRequirementPlanningReadModel,
    resourceId: string | null,
  ) {
    if (busy) return;
    const fingerprint = [
      "operator",
      requirement.requirement_id,
      resourceId ?? "none",
      snapshot.planning_version,
    ].join("|");
    const key = retryKeys.current.get(fingerprint) ?? mutationKey();
    retryKeys.current.set(fingerprint, key);
    setBusy(`operator:${requirement.requirement_id}`);
    setFeedback(null);
    try {
      if (requirement.origin === "PROJECT_DIRECT") {
        if (
          !requirement.asset_id
          || !requirement.allocation_start_date
          || !requirement.allocation_end_date
        ) {
          throw new Error("La réservation projet doit être matérialisée avant de choisir un opérateur.");
        }
        await updateProjectDirectReservation(
          requirement.requirement_id,
          {
            asset_id: requirement.asset_id,
            start_date: requirement.allocation_start_date,
            end_date: requirement.allocation_end_date,
            operator_resource_id: resourceId,
            expected_planning_version: snapshot.planning_version,
          },
          key,
        );
      } else if (requirement.origin === "SEGMENT") {
        if (
          !requirement.asset_id
          || !requirement.allocation_start_date
          || !requirement.allocation_end_date
        ) {
          throw new Error("La réservation de segment doit être matérialisée avant de modifier l’opérateur.");
        }
        await updateSegmentReservation(
          requirement.requirement_id,
          {
            asset_id: requirement.asset_id,
            start_date: requirement.allocation_start_date,
            end_date: requirement.allocation_end_date,
            operator_resource_id: resourceId,
            expected_planning_version: snapshot.planning_version,
          },
          key,
        );
      } else {
        await setAssetRequirementOperator(
          requirement.requirement_id,
          {
            operator_resource_id: resourceId,
            expected_planning_version: snapshot.planning_version,
          },
          key,
        );
      }
      retryKeys.current.delete(fingerprint);
      setFeedback({
        tone: "success",
        message: resourceId
          ? "Opérateur qualifiant enregistré."
          : "Opérateur qualifiant retiré.",
      });
      onRefresh();
    } catch (reason: unknown) {
      if (reason instanceof ApiError && reason.code && STALE_CODES.has(reason.code)) {
        retryKeys.current.delete(fingerprint);
        setFeedback({
          tone: "info",
          message: "Le planning a changé. Le snapshot est actualisé; vérifie l’opérateur puis réessaie.",
        });
        onRefresh();
      } else if (reason instanceof TypeError) {
        setFeedback({
          tone: "info",
          message: "La réponse est incertaine. Réessaie la même affectation : la même clé d’idempotence sera réutilisée.",
        });
      } else {
        retryKeys.current.delete(fingerprint);
        setFeedback({ tone: "error", message: messageFromError(reason) });
      }
    } finally {
      setBusy(null);
    }
  }

  async function addUnavailability() {
    if (!unavailableAssetId || !unavailableStart || !unavailableEnd || busy) return;
    setBusy("unavailability:add");
    setFeedback(null);
    try {
      await addAssetUnavailability(unavailableAssetId, {
        start_date: unavailableStart,
        end_date: unavailableEnd,
        reason: unavailableReason.trim() || null,
        expected_planning_version: snapshot.planning_version,
      });
      setUnavailableReason("");
      setFeedback({ tone: "success", message: "Indisponibilité ajoutée au planning partagé." });
      onRefresh();
    } catch (reason: unknown) {
      if (reason instanceof ApiError && reason.code && STALE_CODES.has(reason.code)) {
        setFeedback({
          tone: "info",
          message: "Le planning a changé. Le snapshot est actualisé; vérifie les dates puis réessaie.",
        });
        onRefresh();
      } else {
        setFeedback({ tone: "error", message: messageFromError(reason) });
      }
    } finally {
      setBusy(null);
    }
  }

  async function removeUnavailability(assetId: string, id: string) {
    if (busy) return;
    setBusy(`unavailability:${id}`);
    setFeedback(null);
    try {
      await removeAssetUnavailability(assetId, id, snapshot.planning_version);
      setFeedback({ tone: "success", message: "Indisponibilité retirée." });
      onRefresh();
    } catch (reason: unknown) {
      if (reason instanceof ApiError && reason.code && STALE_CODES.has(reason.code)) {
        setFeedback({
          tone: "info",
          message: "Le planning a changé. Le snapshot est actualisé; vérifie l’indisponibilité puis réessaie.",
        });
        onRefresh();
      } else {
        setFeedback({ tone: "error", message: messageFromError(reason) });
      }
    } finally {
      setBusy(null);
    }
  }

  const activeAssets = snapshot.assets.filter((asset) => asset.active);
  const unassigned = snapshot.asset_requirements.filter(
    (requirement) => !requirement.asset_id,
  ).length;

  return (
    <section className="asset-planning-panel" aria-label="Planning des actifs">
      <div className="asset-planning-heading">
        <div>
          <span className="eyebrow">Ressources réservables non humaines</span>
          <h2>Actifs et réservations</h2>
          <p>
            Occupation exclusive par unité/jour. Les réservations d’actifs partagent le même planning_version que les mutations humaines.
          </p>
        </div>
        <div className="asset-planning-metrics">
          <span><strong>{snapshot.asset_requirements.length}</strong> besoin(s)</span>
          <span><strong>{unassigned}</strong> à réserver</span>
          <span><strong>{snapshot.asset_diagnostics.length}</strong> diagnostic(s)</span>
        </div>
      </div>

      {feedback && (
        <div className={`asset-planning-feedback is-${feedback.tone}`} role={feedback.tone === "error" ? "alert" : "status"}>
          {feedback.message}
        </div>
      )}

      {canManage && (
        <DirectAssetReservationForm
          snapshot={snapshot}
          canManage={canManage}
          onRefresh={onRefresh}
        />
      )}

      {snapshot.asset_diagnostics.length > 0 && (
        <div className="asset-diagnostic-list" aria-label="Diagnostics actifs">
          {snapshot.asset_diagnostics.map((diagnostic: AssetPlanningDiagnosticReadModel, index) => (
            <article
              className={`asset-diagnostic is-${diagnosticTone(diagnostic.code)}`}
              key={`${diagnostic.code}:${diagnostic.requirement_id ?? diagnostic.asset_id ?? index}`}
            >
              <strong>{diagnostic.code}</strong>
              <span>{diagnostic.message}</span>
            </article>
          ))}
        </div>
      )}

      <div className="asset-planning-columns">
        <div className="asset-requirements-panel" data-testid="approved-asset-requirements">
          <div className="asset-section-heading">
            <div>
              <strong>Besoins approuvés</strong>
              <span>Sélection d’unité manuelle seulement</span>
            </div>
            <button
              type="button"
              className="text-button"
              data-testid="approved-asset-requirements-toggle"
              aria-expanded={approvedRequirementsExpanded}
              aria-controls="approved-asset-requirements-content"
              onClick={() => setApprovedRequirementsExpanded((value) => !value)}
            >
              {approvedRequirementsExpanded ? "Réduire" : "Développer"}
            </button>
          </div>
          {approvedRequirementsExpanded && (
            <div
              className="asset-approved-workspace"
              id="approved-asset-requirements-content"
              data-testid="approved-asset-requirements-content"
            >
              <div className="asset-approved-toolbar">
                <label className="asset-approved-search">
                  <span>Filtrer les besoins approuvés</span>
                  <input
                    type="search"
                    aria-label="Filtrer les besoins approuvés"
                    value={approvedSearch}
                    onChange={(event) => setApprovedSearch(event.target.value)}
                    placeholder="Projet, DMO, code ou type d’actif…"
                  />
                </label>
                <div className="asset-approved-filters" aria-label="Filtrer les besoins approuvés">
                  <button
                    type="button"
                    className={approvedStatusFilter === "unreserved" ? "secondary-button is-active" : "secondary-button"}
                    aria-pressed={approvedStatusFilter === "unreserved"}
                    onClick={() => setApprovedStatusFilter((value) => value === "unreserved" ? null : "unreserved")}
                  >
                    À réserver ({searchedUnreservedCount})
                  </button>
                  <button
                    type="button"
                    className={approvedStatusFilter === "reserved" ? "secondary-button is-active" : "secondary-button"}
                    aria-pressed={approvedStatusFilter === "reserved"}
                    onClick={() => setApprovedStatusFilter((value) => value === "reserved" ? null : "reserved")}
                  >
                    Réservé ({searchedReservedCount})
                  </button>
                </div>
              </div>

              <div className="asset-approved-master-detail">
                <div
                  className="asset-approved-master"
                  role="listbox"
                  aria-label="Besoins d’actifs approuvés"
                  data-testid="approved-asset-master-list"
                >
                  {snapshot.asset_requirements.length === 0 ? (
                    <div className="asset-empty">Aucun besoin approuvé dans cette fenêtre.</div>
                  ) : visibleApprovedRequirements.length === 0 ? (
                    <div className="asset-empty">Aucun besoin ne correspond à la recherche ou au filtre.</div>
                  ) : visibleApprovedRequirements.map((requirement) => {
                    const selected = requirement.requirement_id === selectedRequirementId;
                    return (
                      <button
                        type="button"
                        role="option"
                        className={selected ? "asset-approved-master-item is-selected" : "asset-approved-master-item"}
                        data-requirement-id={requirement.requirement_id}
                        aria-selected={selected}
                        onClick={() => setSelectedRequirementId(requirement.requirement_id)}
                        key={requirement.requirement_id}
                      >
                        <span className="asset-approved-master-project">
                          <strong>{requirement.project_number || "Sans projet"}</strong>
                          <span className={requirement.asset_id ? "asset-status is-assigned" : "asset-status"}>
                            {requirement.asset_id ? "Réservé" : "À réserver"}
                          </span>
                        </span>
                        {requirement.demand_number && (
                          <span className="asset-approved-master-demand">{requirement.demand_number}</span>
                        )}
                        <span className="asset-approved-master-type">
                          {requirement.asset_type_code} — {requirement.asset_type_label}
                        </span>
                      </button>
                    );
                  })}
                </div>

                <div
                  className="asset-approved-detail"
                  role="region"
                  aria-label="Détail du besoin d’actif sélectionné"
                  data-testid="approved-asset-detail"
                >
                  {selectedRequirement ? (
                    <AssetRequirementDetail
                      key={selectedRequirement.requirement_id}
                      requirement={selectedRequirement}
                      snapshot={snapshot}
                      canManage={canManage}
                      busy={
                        busy === `reserve:${selectedRequirement.requirement_id}`
                        || busy === `operator:${selectedRequirement.requirement_id}`
                      }
                      onReserve={(row, assetId, startDate, endDate) => void reserve(row, assetId, startDate, endDate)}
                      onOperator={(row, resourceId) => void assignOperator(row, resourceId)}
                      onOpenDemand={onOpenDemand}
                    />
                  ) : (
                    <div className="asset-approved-detail-empty">
                      Aucun besoin d'actif sélectionné
                    </div>
                  )}
                </div>
              </div>
            </div>
          )}
        </div>

        <div className="asset-unavailability-panel">
          <div className="asset-section-heading">
            <strong>Indisponibilités</strong>
            <span>Maintenance, prêt, bris ou autre blocage</span>
          </div>
          {canManage && (
            <div className="asset-unavailability-form">
              <label>
                <span>Actif</span>
                <select
                  value={unavailableAssetId}
                  onChange={(event) => setUnavailableAssetId(event.target.value)}
                  disabled={Boolean(busy)}
                >
                  <option value="">Sélectionner…</option>
                  {activeAssets.map((asset) => (
                    <option value={asset.id} key={asset.id}>
                      {asset.code} — {asset.label}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                <span>Début</span>
                <input type="date" value={unavailableStart} onChange={(event) => setUnavailableStart(event.target.value)} disabled={Boolean(busy)} />
              </label>
              <label>
                <span>Fin</span>
                <input type="date" min={unavailableStart} value={unavailableEnd} onChange={(event) => setUnavailableEnd(event.target.value)} disabled={Boolean(busy)} />
              </label>
              <label className="span-2">
                <span>Raison</span>
                <input value={unavailableReason} onChange={(event) => setUnavailableReason(event.target.value)} placeholder="Ex. entretien préventif" disabled={Boolean(busy)} />
              </label>
              <button
                type="button"
                className="secondary-button span-2"
                onClick={() => void addUnavailability()}
                disabled={Boolean(busy) || !unavailableAssetId || !unavailableStart || !unavailableEnd || unavailableEnd < unavailableStart}
              >
                Ajouter l’indisponibilité
              </button>
            </div>
          )}
          <div className="asset-unavailability-list">
            {snapshot.asset_unavailability.length === 0 ? (
              <div className="asset-empty">Aucune indisponibilité dans cette fenêtre.</div>
            ) : snapshot.asset_unavailability.map((row) => {
              const asset = assetsById.get(row.asset_id);
              return (
                <article key={row.id}>
                  <div>
                    <strong>{asset ? `${asset.code} — ${asset.label}` : row.asset_id}</strong>
                    <span>{row.start_date} → {row.end_date}</span>
                    {row.reason && <small>{row.reason}</small>}
                  </div>
                  {canManage && (
                    <button
                      type="button"
                      className="text-button danger"
                      disabled={Boolean(busy)}
                      onClick={() => void removeUnavailability(row.asset_id, row.id)}
                    >
                      Retirer
                    </button>
                  )}
                </article>
              );
            })}
          </div>
        </div>
      </div>

      <AssetUnitOccupancyPanel snapshot={snapshot} />
    </section>
  );
}
