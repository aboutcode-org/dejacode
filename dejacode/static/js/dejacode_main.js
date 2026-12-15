/*
#
# Copyright (c) nexB Inc. and others. All rights reserved.
# DejaCode is a trademark of nexB Inc.
# SPDX-License-Identifier: AGPL-3.0-only
# See https://github.com/aboutcode-org/dejacode for support or download.
# See https://aboutcode.org for more information about AboutCode FOSS projects.
#
*/

function setupTooltips() {
  // Enables all tooltips
  const tooltipTriggerList = document.querySelectorAll('[data-bs-toggle="tooltip"]');
  const tooltips = Array.from(tooltipTriggerList).map(element => {
    return bootstrap.Tooltip.getOrCreateInstance(element, {
      container: 'body'
    });
  });
}

function setupPopovers() {
  // Enables all popovers
  const popoverTriggerList = document.querySelectorAll('[data-bs-toggle="popover"]');
  const popovers = Array.from(popoverTriggerList).map(element => {
    return new bootstrap.Popover(element, {
      container: 'body',
      html: true
    });
  });
}

function setupSelectionCheckboxes() {
  const selectAllCheckbox = document.getElementById("checkbox-select-all");
  if (!selectAllCheckbox) return;

  const parentTable = selectAllCheckbox.closest("table");
  const rowCheckboxes = parentTable.querySelectorAll("tbody input[type='checkbox']");
  let lastChecked; // Store the last checked checkbox

  if (!rowCheckboxes) return;

  // Select-all checkboxes
  if (selectAllCheckbox) {
    selectAllCheckbox.addEventListener("click", function() {
      rowCheckboxes.forEach(function(checkbox) {
        checkbox.checked = selectAllCheckbox.checked;
      });
    });
  }

  // Add a click event listener to each row checkbox to handle individual selections
  rowCheckboxes.forEach((checkbox) => {
    checkbox.addEventListener("click", function (event) {
      if (event.shiftKey && lastChecked) {
        // Determine the index of the clicked checkbox
        const currentCheckboxIndex = Array.from(rowCheckboxes).indexOf(checkbox);
        const lastCheckedIndex = Array.from(rowCheckboxes).indexOf(lastChecked);

        // Determine the range of checkboxes to check/uncheck
        const startIndex = Math.min(currentCheckboxIndex, lastCheckedIndex);
        const endIndex = Math.max(currentCheckboxIndex, lastCheckedIndex);

        // Toggle the checkboxes within the range
        for (let i = startIndex; i <= endIndex; i++) {
          rowCheckboxes[i].checked = checkbox.checked;
        }
      }

      // Update the last checked checkbox
      lastChecked = checkbox;

      // Check if all row checkboxes are checked and update the "Select All" checkbox accordingly
      if (selectAllCheckbox) {
        selectAllCheckbox.checked = Array.from(rowCheckboxes).every((cb) => cb.checked);
      }

    });
  });
}

function setupBackToTop() {
  // Get the back-to-top button element
  const backToTopButton = document.getElementById('back-to-top');

  // Add a scroll event listener
  window.addEventListener('scroll', function () {
    if (window.scrollY >= 250) { // Page is scrolled more than 250px
      backToTopButton.style.display = 'block';
    } else {
      backToTopButton.style.display = 'none';
    }
  });

  // Add a click event listener to scroll back to the top
  backToTopButton.addEventListener('click', function () {
    window.scrollTo(0, 0);
  });
}

function setupHTMX() {
  // Triggered on each inserted element, including the ones swapped next to the target
  document.body.addEventListener('htmx:load', function(evt) {
    const loadedElement = evt.detail.elt;
    const tooltipElements = Array.from(loadedElement.querySelectorAll('[data-bs-toggle="tooltip"]'));
    if (loadedElement.matches('[data-bs-toggle="tooltip"]')) {
      tooltipElements.push(loadedElement);
    }
    // `getOrCreateInstance` as the initial page content is also loaded through this event
    tooltipElements.forEach(element => {
      bootstrap.Tooltip.getOrCreateInstance(element, { container: 'body' });
    });
  });

  // Triggered after new content has been swapped in
  document.body.addEventListener('htmx:afterSwap', function(evt) {
    const loadedContent = evt.detail.elt;

    // Enables all popover of the inserted HTML
    Array.from(loadedContent.querySelectorAll('[data-bs-toggle="popover"]')).forEach(element => {
      new bootstrap.Popover(element, { container: 'body' });
    });

    // Disable the tab if a "disable-tab" CSS class if found in the loaded content
    if (loadedContent.querySelectorAll('.disable-tab').length > 0) {
        const tabPaneElement = loadedContent.closest('.tab-pane');
        // Find the corresponding button using its aria-controls attribute
        const buttonId = tabPaneElement.getAttribute('aria-labelledby');
        const button = document.querySelector(`#${buttonId}`);
        if (button) {
            button.disabled = true;
        }
    }
  });

  // Triggered when an HTTP response error (non-200 or 300 response code) occurs
  document.addEventListener('htmx:responseError', function (event) {
    event.target.innerHTML = '<div class="h5 ms-4 text-danger">Error fetching</div>';
  });
}

function setupSearchModal() {
  const searchForm = document.getElementById('search-form');
  const searchInput = document.getElementById('search-input');
  const searchModal = document.getElementById('search-modal');

  if (!searchModal) return;

  // Apply a scope button as the active one and sync the form action
  const applyScope = (button) => {
    document.querySelectorAll('.search-scope-btn').forEach(b => b.classList.remove('active'));
    button.classList.add('active');
    searchForm.setAttribute('action', button.dataset.scopeAction);
  };

  // Sync form action with the currently active scope button on page load
  const activeButton = document.querySelector('.search-scope-btn.active');
  if (searchForm && activeButton) {
    searchForm.setAttribute('action', activeButton.dataset.scopeAction);
  }

  // Scope selector buttons
  if (searchForm) {
    document.querySelectorAll('.search-scope-btn').forEach(button => {
      button.addEventListener('click', () => {
        applyScope(button);
        searchInput.focus();
      });
    });
  }

  // Autofocus input when modal opens
  searchModal.addEventListener('shown.bs.modal', () => {
    searchInput.focus();
    searchInput.select();
  });

  // Move focus out before aria-hidden is restored to avoid accessibility warning
  searchModal.addEventListener('hide.bs.modal', () => {
    if (document.activeElement) document.activeElement.blur();
  });

  // Keyboard shortcuts: Ctrl/Cmd+K and / to open the modal
  document.addEventListener('keydown', (event) => {
    const isTyping = ['INPUT', 'TEXTAREA', 'SELECT'].includes(document.activeElement.tagName) || document.activeElement.isContentEditable;
    const modalInstance = bootstrap.Modal.getOrCreateInstance(searchModal);

    if ((event.ctrlKey || event.metaKey) && event.key === 'k') {
      event.preventDefault();
      modalInstance.show();
    } else if (event.key === '/' && !isTyping) {
      event.preventDefault();
      modalInstance.show();
    }
  });
}

function setupThemeSwitcher() {
  // Reflects the active theme on the dropdown buttons since Bootstrap's own
  // script targets its docs-specific markup and skips ours.
  const getActiveTheme = () => localStorage.getItem('theme') || 'auto';

  const markActiveTheme = theme => {
    document.querySelectorAll('[data-bs-theme-value]').forEach(btn => {
      const isActive = btn.getAttribute('data-bs-theme-value') === theme;
      btn.classList.toggle('active', isActive);
      btn.setAttribute('aria-pressed', isActive);
    });
  };

  markActiveTheme(getActiveTheme());

  document.querySelectorAll('[data-bs-theme-value]').forEach(btn => {
    btn.addEventListener('click', () => {
      markActiveTheme(btn.getAttribute('data-bs-theme-value'));
    });
  });
}

function setupPlatformHints() {
  const isMac = navigator.userAgentData
    ? navigator.userAgentData.platform === 'macOS'
    : /Mac/.test(navigator.platform);

  if (!isMac) return;

  const searchSubmitKey = document.getElementById('search-submit-key');
  if (searchSubmitKey) {
    searchSubmitKey.textContent = 'Return';
  }
}

function setupDismissibleAlerts() {
  // Hide announcements dismissed by the user via localStorage.
  // The stored value is the announcement text itself, so when the
  // admin updates the message, it automatically reappears for everyone.

  const alert = document.getElementById('announcement-alert');
  if (!alert) return;

  const text = alert.textContent.trim();
  if (localStorage.getItem('dismissed_announcement') === text) {
    alert.remove();
    return;
  }

  alert.classList.remove('d-none');
  alert.addEventListener('closed.bs.alert', () => {
    localStorage.setItem('dismissed_announcement', text);
  });
}

function setupScrollToTargets() {
  // Scroll to an in-page section when an element with data-scroll-to is clicked.
  // The offset accounts for the sticky header via the body's padding-top.
  document.addEventListener('click', (event) => {
    const trigger = event.target.closest('[data-scroll-to]');
    if (!trigger) return;
    const target = document.getElementById(trigger.dataset.scrollTo);
    if (!target) return;
    const offset = parseFloat(getComputedStyle(document.body).paddingTop) || 0;
    const top = target.getBoundingClientRect().top + window.scrollY - offset;
    window.scrollTo({ top, behavior: 'smooth' });
  });
}

function setupPaginationKeys() {
  // Arrow key navigation for the page's own pagination. Pagination living inside
  // a .tab-content is excluded: arrow keys there belong to the tab's own logic.
  // Disabled links render as <span> (no href), so querying <a> skips them.
  const isPageLevel = (link) => link && !link.closest('.tab-content');
  const previousLink = [...document.querySelectorAll('a.page-link[aria-label="Previous"]')].find(isPageLevel);
  const nextLink = [...document.querySelectorAll('a.page-link[aria-label="Next"]')].find(isPageLevel);
  if (!previousLink && !nextLink) return;

  const anyInputHasFocus = () => document.querySelector('input:focus, textarea:focus') !== null;

  document.addEventListener('keydown', (event) => {
    if (anyInputHasFocus()) return;
    if (event.key === 'ArrowLeft' && previousLink) {
      event.preventDefault();
      window.location.href = previousLink.href;
    } else if (event.key === 'ArrowRight' && nextLink) {
      event.preventDefault();
      window.location.href = nextLink.href;
    }
  });
}

function setupClipboardButtons() {
  // Copy the content of the element following a `.btn-clipboard` button.
  // Delegated on the document to support the content loaded asynchronously.
  document.addEventListener('click', async (event) => {
    const button = event.target.closest('.btn-clipboard');
    if (!button) return;

    await navigator.clipboard.writeText(button.nextElementSibling.innerText);

    const tooltip = bootstrap.Tooltip.getOrCreateInstance(button);
    tooltip.setContent({'.tooltip-inner': 'Copied!'});
    button.addEventListener('hidden.bs.tooltip', () => {
      tooltip.setContent({'.tooltip-inner': 'Copy to clipboard'});
    }, {once: true});
  });
}

document.addEventListener('DOMContentLoaded', () => {
  DejaCode.displayOverlay = function(text) {
    const overlay = document.createElement('div');
    overlay.id = 'overlay';
    overlay.textContent = text;

    Object.assign(overlay.style, {
        position: 'fixed',
        top: 0,
        left: 0,
        width: '100%',
        height: '100%',
        backgroundColor: 'rgba(0, 0, 0, .5)',
        zIndex: 10000,
        verticalAlign: 'middle',
        paddingTop: '300px',
        textAlign: 'center',
        color: '#fff',
        fontSize: '30px',
        fontWeight: 'bold',
        cursor: 'wait'
    });

    document.body.appendChild(overlay);
  }

  // Ask for confirmation before leaving the page with unsaved changes in the forms
  DejaCode.warnOnUnsavedChanges = (selector) => {
    let hasUnsavedChanges = false;
    document.querySelectorAll(selector).forEach((form) => {
      form.addEventListener('input', () => { hasUnsavedChanges = true; });
      form.addEventListener('submit', () => { hasUnsavedChanges = false; });
    });
    window.addEventListener('beforeunload', (event) => {
      if (hasUnsavedChanges) event.preventDefault();
    });
  };

  setupTooltips();
  setupPopovers();
  setupSelectionCheckboxes();
  setupBackToTop();
  setupHTMX();
  setupSearchModal();
  setupThemeSwitcher();
  setupPlatformHints();
  setupDismissibleAlerts();
  setupScrollToTargets();
  setupPaginationKeys();
  setupClipboardButtons();
});
