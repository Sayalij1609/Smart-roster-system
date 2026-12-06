import { useCallback, useEffect, useRef, useState } from 'react';
import { parseMasterApiError } from '../services/masterDataService';

/**
 * Shared mutation state manager for master-data CRUD workflows with duplicate-submit protection.
 */
export function useMasterEntityActions({
  entityLabel,
  idField,
  getRecordTitle,
  createFn,
  updateFn,
  deleteFn,
  onSuccessReload,
}) {
  const [feedback, setFeedback] = useState(null);
  const [formModal, setFormModal] = useState(null);
  const [formBusy, setFormBusy] = useState(false);
  const [formError, setFormError] = useState(null);

  const [deleteTarget, setDeleteTarget] = useState(null);
  const [deleteBusy, setDeleteBusy] = useState(false);
  const [deleteError, setDeleteError] = useState(null);

  const [statusBusyId, setStatusBusyId] = useState(null);

  const isMutatingRef = useRef(false);
  const mutationControllerRef = useRef(null);

  useEffect(() => {
    return () => {
      mutationControllerRef.current?.abort();
    };
  }, []);

  const clearFeedback = useCallback(() => {
    setFeedback(null);
  }, []);

  const openCreate = useCallback(() => {
    setFormError(null);
    setFormModal({ mode: 'create', record: null });
  }, []);

  const openEdit = useCallback((record) => {
    setFormError(null);
    setFormModal({ mode: 'edit', record });
  }, []);

  const closeFormModal = useCallback(() => {
    if (isMutatingRef.current) {
      return;
    }
    setFormError(null);
    setFormModal(null);
  }, []);

  const openDelete = useCallback((record) => {
    setDeleteError(null);
    setDeleteTarget(record);
  }, []);

  const closeDelete = useCallback(() => {
    if (isMutatingRef.current) {
      return;
    }
    setDeleteError(null);
    setDeleteTarget(null);
  }, []);

  const submitForm = useCallback(
    async (payload) => {
      if (isMutatingRef.current || !formModal) {
        return false;
      }

      isMutatingRef.current = true;
      setFormBusy(true);
      setFormError(null);

      const controller = new AbortController();
      mutationControllerRef.current = controller;

      try {
        let savedRecord;
        if (formModal.mode === 'create') {
          savedRecord = await createFn(payload, { signal: controller.signal });
          const regenSuffix = savedRecord?.auto_regeneration?.triggered
            ? ` • ${savedRecord.auto_regeneration.message}`
            : '';
          setFeedback({
            type: 'success',
            message: `${entityLabel} "${getRecordTitle(savedRecord)}" created successfully.${regenSuffix}`,
          });
        } else {
          const targetId = formModal.record?.[idField];
          savedRecord = await updateFn(targetId, payload, {
            signal: controller.signal,
          });
          const regenSuffix = savedRecord?.auto_regeneration?.triggered
            ? ` • ${savedRecord.auto_regeneration.message}`
            : '';
          setFeedback({
            type: 'success',
            message: `${entityLabel} "${getRecordTitle(savedRecord)}" updated successfully.${regenSuffix}`,
          });
        }

        setFormModal(null);
        onSuccessReload?.(savedRecord);
        return true;
      } catch (err) {
        const parsed = parseMasterApiError(err);
        if (!parsed.isCanceled) {
          setFormError(parsed.message);
        }
        return false;
      } finally {
        isMutatingRef.current = false;
        setFormBusy(false);
        mutationControllerRef.current = null;
      }
    },
    [createFn, entityLabel, formModal, getRecordTitle, idField, onSuccessReload, updateFn]
  );

  const confirmDelete = useCallback(async () => {
    if (isMutatingRef.current || !deleteTarget) {
      return;
    }

    isMutatingRef.current = true;
    setDeleteBusy(true);
    setDeleteError(null);

    const controller = new AbortController();
    mutationControllerRef.current = controller;

    try {
      const targetId = deleteTarget[idField];
      const title = getRecordTitle(deleteTarget);
      const response = await deleteFn(targetId, { signal: controller.signal });
      setDeleteTarget(null);
      setFeedback({
        type: 'success',
        message: response?.message || `${entityLabel} "${title}" deleted.`,
      });
      onSuccessReload?.(response);
    } catch (err) {
      const parsed = parseMasterApiError(err);
      if (!parsed.isCanceled) {
        setDeleteError(parsed);
      }
    } finally {
      isMutatingRef.current = false;
      setDeleteBusy(false);
      mutationControllerRef.current = null;
    }
  }, [deleteFn, deleteTarget, entityLabel, getRecordTitle, idField, onSuccessReload]);

  const toggleStatus = useCallback(
    async (record, forcedStatus = null) => {
      if (isMutatingRef.current || !record) {
        return;
      }

      const targetId = record[idField];
      const currentStatus = String(record.status || '').toLowerCase();
      const nextStatus =
        forcedStatus || (currentStatus === 'active' ? 'Inactive' : 'Active');

      isMutatingRef.current = true;
      setStatusBusyId(targetId);

      const controller = new AbortController();
      mutationControllerRef.current = controller;

      try {
        const updated = await updateFn(
          targetId,
          { status: nextStatus },
          { signal: controller.signal }
        );
        setDeleteTarget(null);
        setDeleteError(null);
        setFeedback({
          type: 'success',
          message: `${entityLabel} "${getRecordTitle(updated)}" marked as ${updated.status}.`,
        });
        onSuccessReload?.(updated);
      } catch (err) {
        const parsed = parseMasterApiError(err);
        if (!parsed.isCanceled) {
          setFeedback({
            type: 'error',
            message: parsed.message,
          });
        }
      } finally {
        isMutatingRef.current = false;
        setStatusBusyId(null);
        mutationControllerRef.current = null;
      }
    },
    [entityLabel, getRecordTitle, idField, onSuccessReload, updateFn]
  );

  const deactivateDeleteTarget = useCallback(async () => {
    if (!deleteTarget) {
      return;
    }
    setDeleteBusy(true);
    try {
      await toggleStatus(deleteTarget, 'Inactive');
    } finally {
      setDeleteBusy(false);
    }
  }, [deleteTarget, toggleStatus]);

  return {
    feedback,
    setFeedback,
    clearFeedback,
    formModal,
    formBusy,
    formError,
    setFormError,
    openCreate,
    openEdit,
    closeFormModal,
    submitForm,
    deleteTarget,
    deleteBusy,
    deleteError,
    openDelete,
    closeDelete,
    confirmDelete,
    deactivateDeleteTarget,
    statusBusyId,
    toggleStatus,
  };
}
