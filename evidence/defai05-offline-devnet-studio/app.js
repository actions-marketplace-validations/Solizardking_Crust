(function () {
  'use strict';

  const Planner = window.CrustDefai05;
  if (!Planner) throw new Error('Offline planner module did not load.');

  const $ = (id) => document.getElementById(id);
  const state = { draft: null, sealed: null, exported: null, clusterLock: null };
  const number = (value) => new Intl.NumberFormat('en-US', { maximumFractionDigits: 0 }).format(BigInt(value));
  $('create-plan').disabled = true;

  function setMessage(id, message, kind) {
    const node = $(id);
    node.textContent = message || '';
    node.className = 'message' + (kind ? ' ' + kind : '');
  }

  function showTotals(plan) {
    const preview = Planner.previewPlan(plan);
    $('preview-count').textContent = preview.actionCount + ' action' + (preview.actionCount === 1 ? '' : 's');
    $('total-amount').textContent = number(preview.totalAmountLamports) + ' lamports';
    $('total-fees').textContent = number(preview.totalIllustrativeFeeLamports) + ' lamports';
    const body = $('action-rows');
    body.replaceChildren();
    if (!preview.actions.length) {
      const row = document.createElement('tr');
      row.className = 'empty-row';
      const cell = document.createElement('td');
      cell.colSpan = 4;
      cell.textContent = 'No actions added yet.';
      row.appendChild(cell);
      body.appendChild(row);
    } else {
      preview.actions.forEach((action) => {
        const row = document.createElement('tr');
        [String(action.sequence), action.label + ' — ' + action.meaning, number(action.amountLamports), number(action.feeLamports)].forEach((value) => {
          const cell = document.createElement('td');
          cell.textContent = value;
          row.appendChild(cell);
        });
        body.appendChild(row);
      });
    }
    $('final-reviewed').disabled = preview.actions.length === 0 || state.draft === null;
    $('seal-plan').disabled = preview.actions.length === 0 || state.draft === null || state.sealed !== null;
  }

  function resetPlanState() {
    state.draft = null;
    state.sealed = null;
    state.exported = null;
    $('builder').classList.add('is-disabled');
    $('export').classList.add('is-disabled');
    $('action-reviewed').checked = false;
    $('final-reviewed').checked = false;
    $('add-action').disabled = true;
    $('seal-plan').disabled = true;
    $('download-plan').disabled = true;
    $('json-output').value = '';
    $('base64-output').value = '';
    showTotals(Planner.createDraft());
    setMessage('setup-message', '');
    setMessage('action-message', '');
    setMessage('seal-message', '');
    setMessage('export-message', '');
  }

  $('cluster-lock-file').addEventListener('change', async (event) => {
    state.clusterLock = null;
    $('create-plan').disabled = true;
    resetPlanState();
    $('cluster-lock-status').textContent = 'Lock file required';
    $('cluster-lock-status').className = 'status-tag status-neutral';
    const file = event.target.files && event.target.files[0];
    if (!file) {
      setMessage('lock-message', 'No lock file selected. Draft creation remains disabled.');
      return;
    }
    try {
      if (file.size > 16384) throw new Error('Cluster lock file is unexpectedly large.');
      const parsed = JSON.parse(await file.text());
      Planner.validateClusterLockFile(parsed);
      state.clusterLock = parsed;
      $('cluster-lock-status').textContent = 'Lock file verified';
      $('cluster-lock-status').className = 'status-tag';
      $('create-plan').disabled = false;
      setMessage('lock-message', 'Local lock file matches every pinned field. This is not a live RPC check.', 'success');
    } catch (error) {
      state.clusterLock = null;
      setMessage('lock-message', error.message + ' Draft creation remains disabled.', 'error');
    }
  });

  $('create-plan').addEventListener('click', () => {
    try {
      if (!state.clusterLock) throw new Error('Load and verify the included cluster-lock.json file first.');
      state.draft = Planner.draftWithTrace(Planner.createDraft({
        cluster: 'devnet',
        clusterLock: state.clusterLock,
        maxTotalLamports: $('max-total').value.trim(),
        maxFeeLamports: $('max-fees').value.trim()
      }));
      state.sealed = null;
      state.exported = null;
      $('builder').classList.remove('is-disabled');
      $('export').classList.add('is-disabled');
      $('json-output').value = '';
      $('base64-output').value = '';
      $('download-plan').disabled = true;
      $('final-reviewed').checked = false;
      $('action-reviewed').checked = false;
      showTotals(state.draft);
      setMessage('setup-message', 'Offline draft created. No wallet or network was contacted.', 'success');
      setMessage('action-message', 'Review each amount and local fee fixture before adding an action.');
      setMessage('seal-message', '');
      setMessage('export-message', '');
    } catch (error) {
      setMessage('setup-message', error.message, 'error');
    }
  });

  function updateAddButton() {
    $('add-action').disabled = state.draft === null || state.sealed !== null || !$('action-reviewed').checked;
  }
  $('action-reviewed').addEventListener('change', updateAddButton);

  function invalidateActionReview() {
    $('action-reviewed').checked = false;
    updateAddButton();
    setMessage('action-message', 'Action details changed. Review the amount and illustrative fee again before adding it.');
  }
  $('action-type').addEventListener('change', invalidateActionReview);
  $('action-amount').addEventListener('input', invalidateActionReview);

  $('add-action').addEventListener('click', () => {
    try {
      if (!state.draft) throw new Error('Create a draft first.');
      if (state.sealed !== null) throw new Error('This plan is sealed. Create a new draft before adding actions.');
      const fee = Planner.FEE_FIXTURE.feeLamportsPerPlannedAction;
      state.draft = Planner.appendAction(state.draft, {
        type: $('action-type').value,
        amountLamports: $('action-amount').value.trim(),
        feeLamports: fee,
        feeSource: Planner.FEE_FIXTURE.sourceId,
        previewedActionFeeLamports: fee,
        previewAcknowledged: $('action-reviewed').checked
      });
      state.draft = Planner.draftWithTrace(state.draft);
      $('action-amount').value = '';
      $('action-reviewed').checked = false;
      updateAddButton();
      $('final-reviewed').checked = false;
      showTotals(state.draft);
      setMessage('action-message', 'Action added to the local draft. Review the updated totals below.', 'success');
      setMessage('seal-message', '');
    } catch (error) {
      setMessage('action-message', error.message, 'error');
    }
  });

  $('final-reviewed').addEventListener('change', () => {
    $('seal-plan').disabled = !state.draft || !$('final-reviewed').checked || state.sealed !== null || state.draft.actions.length === 0;
  });

  $('seal-plan').addEventListener('click', () => {
    try {
      if (!state.draft) throw new Error('Create a draft first.');
      state.sealed = Planner.sealPlan(state.draft, {
        acknowledged: $('final-reviewed').checked,
        previewedFeeTotalLamports: state.draft.totals.previewFeeLamports
      });
      state.sealed = Planner.draftWithTrace(state.sealed);
      $('builder').classList.add('is-disabled');
      $('export').classList.remove('is-disabled');
      $('seal-plan').disabled = true;
      setMessage('seal-message', 'Plan sealed. The action list and totals are now immutable in this page.', 'success');
      setMessage('export-message', 'Export contains JSON planning data only — not transaction bytes.', 'success');
      prepareExport();
    } catch (error) {
      setMessage('seal-message', error.message, 'error');
    }
  });

  function prepareExport() {
    if (!state.sealed) return;
    state.exported = Planner.exportPlan(state.sealed);
    $('json-output').value = state.exported.json;
    $('base64-output').value = state.exported.base64;
    $('download-plan').disabled = false;
  }

  $('download-plan').addEventListener('click', () => {
    try {
      if (!state.exported) throw new Error('Seal the plan before exporting.');
      const blob = new Blob([state.exported.json], { type: 'application/json;charset=utf-8' });
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement('a');
      anchor.href = url;
      anchor.download = state.exported.fileName;
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      URL.revokeObjectURL(url);
      setMessage('export-message', 'Local JSON manifest prepared for download. It cannot be signed or broadcast by this app.', 'success');
    } catch (error) {
      setMessage('export-message', error.message, 'error');
    }
  });

  $('fee-unit').textContent = number(Planner.FEE_FIXTURE.feeLamportsPerPlannedAction) + ' lamports';
  updateAddButton();
  showTotals(Planner.createDraft());
})();
