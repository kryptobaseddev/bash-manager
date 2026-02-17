function app() {
  var toastIdCounter = 0;

  // ---- T028: Shared CRUD helpers ----
  var crud = {
    // Wraps fetch with error handling, JSON parsing, Content-Type header
    apiCall: async function(method, url, data) {
      var opts = { method: method };
      if (data !== undefined && data !== null) {
        opts.headers = { 'Content-Type': 'application/json' };
        opts.body = JSON.stringify(data);
      }
      var res = await fetch(url, opts);
      var json = null;
      var text = await res.text();
      if (text) {
        try { json = JSON.parse(text); } catch(e) { /* non-JSON response */ }
      }
      return { ok: res.ok, status: res.status, data: json };
    },

    // Shared delete pattern: calls API, reloads on success, toasts result
    handleDelete: async function(ctx, entityType, url, successMsg, reloadFn) {
      try {
        var result = await crud.apiCall('DELETE', url);
        if (!result.ok) { ctx.toast('Failed to delete', 'error'); return; }
        await reloadFn.call(ctx);
        ctx.toast(successMsg, 'success');
      } catch(e) { ctx.toast('Failed to delete', 'error'); }
    },

    // Shared add pattern: validates, calls API, reloads on success
    handleAdd: async function(ctx, entityType, url, data, validationFn, resetFn, reloadFn, successMsgFn) {
      if (validationFn && !validationFn()) return;
      try {
        var result = await crud.apiCall('POST', url, data);
        if (!result.ok) {
          ctx.toast(result.data && result.data.error ? result.data.error : 'Failed to add ' + entityType, 'error');
          return;
        }
        if (resetFn) resetFn();
        await reloadFn.call(ctx);
        ctx.toast(successMsgFn(result.data), 'success');
      } catch(e) { ctx.toast('Failed to add ' + entityType, 'error'); }
    },

    // Shared update pattern: calls API, reloads on success
    handleUpdate: async function(ctx, entityType, url, data, reloadFn, successMsg) {
      try {
        var result = await crud.apiCall('PUT', url, data);
        if (!result.ok) { ctx.toast('Failed to save', 'error'); return; }
        ctx.cancelEdit();
        await reloadFn.call(ctx);
        ctx.toast(successMsg, 'success');
      } catch(e) { ctx.toast('Failed to save', 'error'); }
    },
  };

  // ---- T029: Tab name list for keyboard navigation ----
  var tabNames = ['variables', 'aliases', 'path', 'issues', 'backups', 'tools'];
  var tabLoadFns = {
    variables: 'loadVariables',
    aliases: 'loadAliases',
    path: 'loadPath',
    issues: 'loadIssues',
    backups: 'loadBackups',
    tools: null,
  };

  return {
    tab: 'variables',
    search: '',
    disconnected: false,
    restarting: false,
    restartCountdown: 0,
    mobileMenuOpen: false,
    errorAnnouncement: '',

    // Data
    variables: [],
    aliases: [],
    pathEntries: [],
    issues: [],
    issueSummary: { error: 0, warning: 0, info: 0 },
    backups: [],
    stats: { variables: 0, aliases: 0, path: 0, issues: 0 },

    // Forms
    newVar: { key: '', value: '' },
    newAlias: { name: '', command: '' },
    newPath: { dir: '', prepend: 'true' },

    // Edit state
    editingLine: null,
    editValue: '',

    // Diff modal
    showDiff: false,
    diffData: { backup: '', diff: '' },
    diffHtml: '',

    // Confirm modal (string-based dispatch, no arrow functions)
    confirmModal: {
      show: false,
      title: '',
      message: '',
      variant: 'confirm',
      actionName: '',
      actionData: null,
    },

    // Toasts
    toasts: [],

    // Export/Import state
    exportSections: { variables: true, aliases: true, path: true },
    exportResult: '',
    importText: '',
    importResult: null,

    // T029: Keyboard navigation state
    selectedIndex: -1,
    showShortcuts: false,

    async init() {
      await this.loadVariables();
      this.loadStats();
      this.startHealthCheck();
      this._initKeyboardNavigation();
    },

    startHealthCheck() {
      setInterval(async function() {
        try {
          var res = await fetch('/api/server/status');
          if (!res.ok) throw new Error();
          this.disconnected = false;
        } catch(e) {
          if (!this.restarting) {
            this.disconnected = true;
          }
        }
      }.bind(this), 5000);
    },

    async loadStats() {
      try {
        var results = await Promise.all([
          fetch('/api/variables').then(function(r) { return r.json(); }),
          fetch('/api/aliases').then(function(r) { return r.json(); }),
          fetch('/api/path').then(function(r) { return r.json(); }),
          fetch('/api/issues').then(function(r) { return r.json(); }),
        ]);
        this.stats = {
          variables: results[0].length,
          aliases: results[1].length,
          path: results[2].length,
          issues: results[3].total,
        };
      } catch(e) {}
    },

    // ---- Confirm Modal (string-based dispatch) ----
    confirmAction(title, message, variant, actionName, actionData) {
      this.confirmModal = {
        show: true,
        title: title,
        message: message,
        variant: variant,
        actionName: actionName,
        actionData: actionData,
      };
    },

    executeConfirm() {
      var name = this.confirmModal.actionName;
      var data = this.confirmModal.actionData;
      this.confirmModal.show = false;
      if (name && typeof this[name] === 'function') {
        this[name](data);
      }
    },

    // ---- Variables ----
    async loadVariables() {
      try {
        var res = await fetch('/api/variables');
        var data = await res.json();
        this.variables = data.map(function(v) {
          return Object.assign({}, v, { revealed: false, real_value: null });
        });
        this.stats.variables = this.variables.length;
      } catch(e) { this.toast('Failed to load variables', 'error'); }
    },

    get filteredVariables() {
      if (!this.search) return this.variables;
      var q = this.search.toLowerCase();
      return this.variables.filter(function(v) {
        return (v.key && v.key.toLowerCase().indexOf(q) !== -1) ||
               (v.value && v.value.toLowerCase().indexOf(q) !== -1);
      });
    },

    async addVariable() {
      var self = this;
      await crud.handleAdd(
        this, 'variable', '/api/variables', this.newVar,
        function() {
          if (!self.newVar.key) return false;
          if (!self.isValidVariableName(self.newVar.key)) {
            self.toast('Invalid variable name. Must start with a letter or underscore and contain only letters, digits, and underscores.', 'error');
            return false;
          }
          return true;
        },
        function() { self.newVar = { key: '', value: '' }; },
        this.loadVariables,
        function(data) { return 'Added ' + data.key; }
      );
    },

    async doDeleteVariable(v) {
      await crud.handleDelete(
        this, 'variable',
        '/api/variables/' + v.line_number,
        'Deleted ' + v.key,
        this.loadVariables
      );
    },

    async toggleReveal(v) {
      if (v.revealed) {
        v.revealed = false;
        return;
      }
      try {
        var result = await crud.apiCall('GET', '/api/variables/' + v.line_number + '/reveal');
        if (result.ok && result.data) {
          v.real_value = result.data.value;
          v.revealed = true;
        }
      } catch(e) { this.toast('Failed to reveal', 'error'); }
    },

    // ---- Aliases ----
    async loadAliases() {
      try {
        var res = await fetch('/api/aliases');
        this.aliases = await res.json();
        this.stats.aliases = this.aliases.length;
      } catch(e) { this.toast('Failed to load aliases', 'error'); }
    },

    get filteredAliases() {
      if (!this.search) return this.aliases;
      var q = this.search.toLowerCase();
      return this.aliases.filter(function(a) {
        return (a.key && a.key.toLowerCase().indexOf(q) !== -1) ||
               (a.value && a.value.toLowerCase().indexOf(q) !== -1);
      });
    },

    async addAlias() {
      var self = this;
      await crud.handleAdd(
        this, 'alias', '/api/aliases', this.newAlias,
        function() {
          if (!self.newAlias.name || !self.newAlias.command) return false;
          if (!self.isValidAliasName(self.newAlias.name)) {
            self.toast('Invalid alias name. Must start with a letter or underscore and contain only letters, digits, underscores, dots, and hyphens.', 'error');
            return false;
          }
          return true;
        },
        function() { self.newAlias = { name: '', command: '' }; },
        this.loadAliases,
        function(data) { return 'Added alias ' + data.name; }
      );
    },

    async doDeleteAlias(a) {
      await crud.handleDelete(
        this, 'alias',
        '/api/aliases/' + a.line_number,
        'Deleted alias ' + a.key,
        this.loadAliases
      );
    },

    async saveAliasEdit(a) {
      await crud.handleUpdate(
        this, 'alias',
        '/api/aliases/' + a.line_number,
        { command: this.editValue },
        this.loadAliases,
        'Alias updated'
      );
    },

    // ---- PATH ----
    async loadPath() {
      try {
        var res = await fetch('/api/path');
        this.pathEntries = await res.json();
        this.stats.path = this.pathEntries.length;
      } catch(e) { this.toast('Failed to load PATH', 'error'); }
    },

    get filteredPath() {
      if (!this.search) return this.pathEntries;
      var q = this.search.toLowerCase();
      return this.pathEntries.filter(function(p) {
        return p.value && p.value.toLowerCase().indexOf(q) !== -1;
      });
    },

    async addPath() {
      var self = this;
      await crud.handleAdd(
        this, 'path', '/api/path',
        { path: this.newPath.dir, prepend: this.newPath.prepend === 'true' },
        function() {
          if (!self.newPath.dir) return false;
          if (!self.isValidPathEntry(self.newPath.dir)) {
            if (self.newPath.dir.indexOf('$PATH') !== -1) {
              self.toast('Do not include $PATH in the entry. Use the prepend/append option instead.', 'error');
            } else {
              self.toast('PATH entry must be an absolute path starting with /, $, or ~.', 'error');
            }
            return false;
          }
          return true;
        },
        function() { self.newPath.dir = ''; },
        this.loadPath,
        function() { return 'PATH entry added'; }
      );
    },

    async doDeletePath(p) {
      await crud.handleDelete(
        this, 'path',
        '/api/path/' + p.line_number,
        'PATH entry removed',
        this.loadPath
      );
    },

    async deduplicatePaths() {
      try {
        var result = await crud.apiCall('POST', '/api/path/dedup');
        if (result.ok && result.data) {
          await this.loadPath();
          this.loadStats();
          this.toast('Removed ' + result.data.removed + ' duplicate PATH entries', 'success');
        }
      } catch(e) { this.toast('Failed to deduplicate', 'error'); }
    },

    // ---- Issues ----
    async loadIssues() {
      try {
        var res = await fetch('/api/issues');
        var data = await res.json();
        this.issues = data.issues;
        this.issueSummary = data.by_severity;
        this.stats.issues = data.total;
      } catch(e) { this.toast('Failed to load issues', 'error'); }
    },

    async fixIssue(issue) {
      if (issue.fix_action === 'remove_duplicates') {
        await this.deduplicatePaths();
        await this.loadIssues();
      } else if (issue.fix_action === 'move_to_env_file') {
        try {
          var result = await crud.apiCall('POST', '/api/issues/fix',
            { type: 'plaintext_secret', line: issue.lines[0] });
          if (!result.ok) { this.toast(result.data && result.data.error ? result.data.error : 'Failed to fix', 'error'); return; }
          if (result.data.changes > 0) {
            this.toast('Secret moved to ~/.env.secrets', 'success');
          } else {
            this.toast('No changes made', 'info');
          }
          await this.loadIssues();
          this.loadStats();
        } catch(e) { this.toast('Failed to fix secret', 'error'); }
      } else if (issue.fix_action === 'keep_last') {
        try {
          var result = await crud.apiCall('POST', '/api/issues/fix',
            { type: 'duplicate_variable' });
          if (!result.ok) { this.toast(result.data && result.data.error ? result.data.error : 'Failed to fix', 'error'); return; }
          if (result.data.changes > 0) {
            this.toast('Removed ' + result.data.changes + ' duplicate variable(s)', 'success');
          } else {
            this.toast('No duplicates found', 'info');
          }
          await this.loadIssues();
          this.loadStats();
        } catch(e) { this.toast('Failed to fix duplicates', 'error'); }
      } else {
        this.toast('Fix type "' + issue.fix_action + '" requires manual action', 'info');
      }
    },

    // ---- Backups ----
    async loadBackups() {
      try {
        var res = await fetch('/api/backup');
        this.backups = await res.json();
      } catch(e) { this.toast('Failed to load backups', 'error'); }
    },

    async createBackup() {
      try {
        var result = await crud.apiCall('POST', '/api/backup');
        if (result.ok && result.data) {
          await this.loadBackups();
          this.toast('Backup created: ' + result.data.backup, 'success');
        }
      } catch(e) { this.toast('Failed to create backup', 'error'); }
    },

    async doRestoreBackup(b) {
      try {
        var result = await crud.apiCall('POST', '/api/backup/' + b.name + '/restore');
        if (!result.ok) { this.toast('Failed to restore', 'error'); return; }
        await this.loadBackups();
        this.loadStats();
        this.toast('Restored from ' + b.name, 'success');
      } catch(e) { this.toast('Failed to restore', 'error'); }
    },

    async diffBackup(b) {
      try {
        var res = await fetch('/api/backup/' + b.name + '/diff');
        var data = await res.json();
        this.diffData = data;

        if (data.diff && data.has_changes) {
          this.diffHtml = this._buildDiffHtml(data.diff);
        } else {
          this.diffHtml = '';
        }
        this.showDiff = true;
      } catch(e) { this.toast('Failed to load diff', 'error'); }
    },

    // ---- Diff rendering helpers ----
    _bashKeywords: /\b(export|alias|PATH|source|if|fi|case|esac|for|done|while|function)\b/g,

    _escapeHtml: function(text) {
      return text
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;');
    },

    _highlightKeywords: function(text) {
      var escaped = this._escapeHtml(text);
      return escaped.replace(this._bashKeywords, '<span class="diff-kw">$1</span>');
    },

    _buildDiffHtml: function(diffText) {
      var lines = diffText.split('\n');
      var html = '<table class="diff-table">';

      var oldLineNum = 0;
      var newLineNum = 0;
      var hunkRe = /^@@\s+-(\d+)(?:,\d+)?\s+\+(\d+)(?:,\d+)?\s+@@(.*)$/;

      for (var i = 0; i < lines.length; i++) {
        var line = lines[i];

        // Skip diff header lines
        if (line.indexOf('---') === 0 || line.indexOf('+++') === 0) {
          continue;
        }

        // Hunk header
        var hunkMatch = hunkRe.exec(line);
        if (hunkMatch) {
          oldLineNum = parseInt(hunkMatch[1], 10);
          newLineNum = parseInt(hunkMatch[2], 10);
          html += '<tr class="diff-line-hunk">';
          html += '<td class="diff-line-num">&hellip;</td>';
          html += '<td colspan="4" class="diff-line-content">' + this._escapeHtml(line) + '</td>';
          html += '</tr>';
          continue;
        }

        // Skip lines before the first hunk
        if (oldLineNum === 0 && newLineNum === 0) continue;

        var prefix = line.charAt(0);
        var content = line.substring(1);

        if (prefix === '-') {
          html += '<tr class="diff-line-del">';
          html += '<td class="diff-line-num">' + oldLineNum + '</td>';
          html += '<td class="diff-line-content">' + this._highlightKeywords(content) + '</td>';
          html += '<td class="diff-gutter"></td>';
          html += '<td class="diff-line-num"></td>';
          html += '<td class="diff-line-content"></td>';
          html += '</tr>';
          oldLineNum++;
        } else if (prefix === '+') {
          html += '<tr class="diff-line-add">';
          html += '<td class="diff-line-num"></td>';
          html += '<td class="diff-line-content"></td>';
          html += '<td class="diff-gutter"></td>';
          html += '<td class="diff-line-num">' + newLineNum + '</td>';
          html += '<td class="diff-line-content">' + this._highlightKeywords(content) + '</td>';
          html += '</tr>';
          newLineNum++;
        } else if (prefix === ' ') {
          html += '<tr class="diff-line-ctx">';
          html += '<td class="diff-line-num">' + oldLineNum + '</td>';
          html += '<td class="diff-line-content">' + this._highlightKeywords(content) + '</td>';
          html += '<td class="diff-gutter"></td>';
          html += '<td class="diff-line-num">' + newLineNum + '</td>';
          html += '<td class="diff-line-content">' + this._highlightKeywords(content) + '</td>';
          html += '</tr>';
          oldLineNum++;
          newLineNum++;
        } else if (line === '\\ No newline at end of file') {
          continue;
        } else if (line === '') {
          continue;
        }
      }

      html += '</table>';
      return html;
    },

    async doDeleteBackup(b) {
      await crud.handleDelete(
        this, 'backup',
        '/api/backup/' + b.name,
        'Backup deleted',
        this.loadBackups
      );
    },

    // ---- Editing ----
    async startEdit(entry) {
      var value = entry.value || '';

      // For secret variables, fetch the real (unmasked) value first
      if (entry.is_secret) {
        try {
          var result = await crud.apiCall('GET', '/api/variables/' + entry.line_number + '/reveal');
          if (result.ok && result.data) {
            value = result.data.value || '';
          }
        } catch(e) {
          this.toast('Failed to load value for editing', 'error');
          return;
        }
      }

      this.editingLine = entry.line_number;
      this.editValue = value;
    },

    cancelEdit() {
      this.editingLine = null;
      this.editValue = '';
    },

    async saveEdit(v) {
      await crud.handleUpdate(
        this, 'variable',
        '/api/variables/' + v.line_number,
        { value: this.editValue },
        this.loadVariables,
        'Variable updated'
      );
    },

    // ---- Server ----
    async doRestart() {
      this.restarting = true;
      this.restartCountdown = 5;
      try {
        await fetch('/api/server/restart', { method: 'POST' });
      } catch(e) {}

      // Countdown display
      var self = this;
      var countdownInterval = setInterval(function() {
        self.restartCountdown--;
        if (self.restartCountdown <= 0) {
          clearInterval(countdownInterval);
        }
      }, 1000);

      // Poll for server to come back (start after 1.5s to let it restart)
      setTimeout(function() {
        var attempts = 0;
        var maxAttempts = 30;
        var pollInterval = setInterval(async function() {
          attempts++;
          try {
            var res = await fetch('/api/server/status');
            if (res.ok) {
              clearInterval(pollInterval);
              self.restarting = false;
              self.restartCountdown = 0;
              location.reload();
            }
          } catch(e) {}
          if (attempts >= maxAttempts) {
            clearInterval(pollInterval);
            self.restarting = false;
            self.disconnected = true;
            self.toast('Restart timed out. Server may need manual restart.', 'error');
          }
        }, 500);
      }, 1500);
    },

    async doShutdown() {
      try {
        await fetch('/api/server/shutdown', { method: 'POST' });
      } catch(e) {
        // Server may close connection before responding — expected
      }
      this.disconnected = true;
    },

    // ---- Toasts ----
    toast(message, type) {
      type = type || 'info';
      var id = ++toastIdCounter;
      var t = { id: id, message: message, type: type, visible: true, timer: null };
      var self = this;

      // Announce errors to screen readers via assertive live region
      if (type === 'error') {
        this.errorAnnouncement = '';
        var announceSelf = this;
        setTimeout(function() { announceSelf.errorAnnouncement = message; }, 50);
      }

      // Auto-dismiss after 5 seconds
      t.timer = setTimeout(function() { self.dismissToast(t); }, 5000);
      this.toasts.push(t);
    },

    dismissToast(t) {
      if (t.timer) clearTimeout(t.timer);
      t.visible = false;
      var self = this;
      // Remove from array after transition
      setTimeout(function() {
        self.toasts = self.toasts.filter(function(x) { return x.id !== t.id; });
      }, 300);
    },

    // ---- Validation ----
    isValidVariableName(name) {
      return /^[A-Za-z_][A-Za-z0-9_]*$/.test(name);
    },

    isValidAliasName(name) {
      return /^[A-Za-z_][A-Za-z0-9_.\-]*$/.test(name);
    },

    isValidPathEntry(dir) {
      if (!dir) return false;
      if (dir.indexOf('$PATH') !== -1) return false;
      return dir.charAt(0) === '/' || dir.charAt(0) === '$' || dir.charAt(0) === '~';
    },

    // ---- Export/Import ----
    async doExport() {
      var sections = [];
      if (this.exportSections.variables) sections.push('variables');
      if (this.exportSections.aliases) sections.push('aliases');
      if (this.exportSections.path) sections.push('path');
      if (sections.length === 0) {
        this.toast('Select at least one section to export', 'error');
        return;
      }
      try {
        var url = '/api/export?sections=' + sections.join(',');
        var res = await fetch(url);
        var data = await res.json();
        if (!res.ok) { this.toast(data.error, 'error'); return; }
        this.exportResult = JSON.stringify(data, null, 2);
        this.toast('Export ready', 'success');
      } catch(e) { this.toast('Failed to export', 'error'); }
    },

    async doExportDownload() {
      var sections = [];
      if (this.exportSections.variables) sections.push('variables');
      if (this.exportSections.aliases) sections.push('aliases');
      if (this.exportSections.path) sections.push('path');
      if (sections.length === 0) {
        this.toast('Select at least one section to export', 'error');
        return;
      }
      try {
        var url = '/api/export?sections=' + sections.join(',');
        var res = await fetch(url);
        var data = await res.json();
        if (!res.ok) { this.toast(data.error, 'error'); return; }
        var json = JSON.stringify(data, null, 2);
        var blob = new Blob([json], { type: 'application/json' });
        var a = document.createElement('a');
        a.href = URL.createObjectURL(blob);
        a.download = 'bashrc-export.json';
        a.click();
        URL.revokeObjectURL(a.href);
        this.toast('Download started', 'success');
      } catch(e) { this.toast('Failed to export', 'error'); }
    },

    handleImportFile: function(event) {
      var file = event.target.files[0];
      if (!file) return;
      var self = this;
      var reader = new FileReader();
      reader.onload = function(e) {
        self.importText = e.target.result;
      };
      reader.readAsText(file);
      // Reset the input so the same file can be selected again
      event.target.value = '';
    },

    async doImport() {
      if (!this.importText) {
        this.toast('Paste or upload JSON to import', 'error');
        return;
      }
      var parsed;
      try {
        parsed = JSON.parse(this.importText);
      } catch(e) {
        this.toast('Invalid JSON format', 'error');
        return;
      }
      try {
        var result = await crud.apiCall('POST', '/api/import', parsed);
        if (!result.ok) { this.toast(result.data && result.data.error ? result.data.error : 'Failed to import', 'error'); return; }
        this.importResult = result.data;
        this.loadStats();
        this.toast('Import completed', 'success');
      } catch(e) { this.toast('Failed to import', 'error'); }
    },

    // ---- Helpers ----
    formatDate(iso) {
      if (!iso) return '';
      var d = new Date(iso);
      return d.toLocaleDateString() + ' ' + d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
    },

    formatSize(bytes) {
      if (bytes < 1024) return bytes + ' B';
      return (bytes / 1024).toFixed(1) + ' KB';
    },

    getConfirmButtonLabel() {
      var labels = { shutdown: 'Shut Down', delete: 'Delete', restore: 'Restore', restart: 'Restart' };
      return labels[this.confirmModal.variant] || 'Confirm';
    },

    // ---- T029: Keyboard Navigation ----

    // Returns the currently visible list for the active tab
    _getCurrentList: function() {
      if (this.tab === 'variables') return this.filteredVariables;
      if (this.tab === 'aliases') return this.filteredAliases;
      if (this.tab === 'path') return this.filteredPath;
      if (this.tab === 'issues') return this.issues;
      if (this.tab === 'backups') return this.backups;
      return [];
    },

    // Checks whether the active element is an input/textarea/select
    _isInputFocused: function() {
      var el = document.activeElement;
      if (!el) return false;
      var tag = el.tagName.toLowerCase();
      return tag === 'input' || tag === 'textarea' || tag === 'select';
    },

    // Switch to a tab by index (0-based), resetting selection
    _switchTab: function(index) {
      if (index < 0 || index >= tabNames.length) return;
      var name = tabNames[index];
      this.tab = name;
      this.selectedIndex = -1;
      var loadFn = tabLoadFns[name];
      if (loadFn && typeof this[loadFn] === 'function') {
        this[loadFn]();
      }
    },

    // Clamp selectedIndex to valid range and scroll selected row into view
    _clampSelection: function() {
      var list = this._getCurrentList();
      if (list.length === 0) {
        this.selectedIndex = -1;
        return;
      }
      if (this.selectedIndex < 0) this.selectedIndex = 0;
      if (this.selectedIndex >= list.length) this.selectedIndex = list.length - 1;
      // Scroll the selected row into view
      setTimeout(function() {
        var row = document.querySelector('tr.kb-selected, .issue-card.kb-selected');
        if (row) row.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
      }, 0);
    },

    // Handle edit for the selected item via keyboard
    _editSelected: function() {
      var list = this._getCurrentList();
      if (this.selectedIndex < 0 || this.selectedIndex >= list.length) return;
      var item = list[this.selectedIndex];
      if (this.tab === 'variables' || this.tab === 'aliases') {
        if (item.editable) this.startEdit(item);
      }
    },

    // Handle delete for the selected item via keyboard
    _deleteSelected: function() {
      var list = this._getCurrentList();
      if (this.selectedIndex < 0 || this.selectedIndex >= list.length) return;
      var item = list[this.selectedIndex];
      if (this.tab === 'variables' && item.editable) {
        this.confirmAction('Delete Variable', 'Delete ' + item.key + '? This will remove it from your .bashrc.', 'delete', 'doDeleteVariable', item);
      } else if (this.tab === 'aliases' && item.editable) {
        this.confirmAction('Delete Alias', 'Delete alias ' + item.key + '? This will remove it from your .bashrc.', 'delete', 'doDeleteAlias', item);
      } else if (this.tab === 'path' && item.editable) {
        this.confirmAction('Remove PATH Entry', 'Remove ' + item.value + ' from PATH?', 'delete', 'doDeletePath', item);
      } else if (this.tab === 'backups') {
        this.confirmAction('Delete Backup', 'Permanently delete backup ' + item.name + '?', 'delete', 'doDeleteBackup', item);
      }
    },

    // Focus the first add-form input in the current tab
    _focusAddForm: function() {
      // Find visible sections by checking tab state
      var sections = document.querySelectorAll('main.content > section');
      for (var i = 0; i < sections.length; i++) {
        var section = sections[i];
        if (section.style.display !== 'none' && section.offsetParent !== null) {
          var input = section.querySelector('.add-form input');
          if (input) { input.focus(); return; }
        }
      }
    },

    // Focus the search/filter input
    _focusSearch: function() {
      var searchInput = document.querySelector('.search-input');
      if (searchInput) searchInput.focus();
    },

    // Initialize global keyboard event listener
    _initKeyboardNavigation: function() {
      var self = this;
      document.addEventListener('keydown', function(e) {
        // Do not handle shortcuts when a modal is open (confirm, diff)
        if (self.confirmModal.show || self.showDiff) return;

        // Close shortcuts modal on Escape
        if (e.key === 'Escape' && self.showShortcuts) {
          self.showShortcuts = false;
          e.preventDefault();
          return;
        }

        // If in an input field, only handle Escape
        if (self._isInputFocused()) {
          if (e.key === 'Escape') {
            document.activeElement.blur();
            if (self.editingLine !== null) self.cancelEdit();
            e.preventDefault();
          }
          return;
        }

        // Tab switching: keys 1-6
        if (e.key >= '1' && e.key <= '6' && !e.ctrlKey && !e.altKey && !e.metaKey) {
          var tabIndex = parseInt(e.key, 10) - 1;
          if (tabIndex < tabNames.length) {
            self._switchTab(tabIndex);
            e.preventDefault();
          }
          return;
        }

        // Show keyboard shortcuts help
        if (e.key === '?') {
          self.showShortcuts = !self.showShortcuts;
          e.preventDefault();
          return;
        }

        // Focus search: /
        if (e.key === '/') {
          var searchableTabs = ['variables', 'aliases', 'path'];
          if (searchableTabs.indexOf(self.tab) !== -1) {
            self._focusSearch();
            e.preventDefault();
          }
          return;
        }

        // Add new item: n
        if (e.key === 'n' && !e.ctrlKey && !e.altKey && !e.metaKey) {
          var addableTabs = ['variables', 'aliases', 'path'];
          if (addableTabs.indexOf(self.tab) !== -1) {
            self._focusAddForm();
            e.preventDefault();
          }
          return;
        }

        // List navigation: j/ArrowDown = next, k/ArrowUp = prev
        if (e.key === 'j' || e.key === 'ArrowDown') {
          self.selectedIndex++;
          self._clampSelection();
          e.preventDefault();
          return;
        }
        if (e.key === 'k' || e.key === 'ArrowUp') {
          if (self.selectedIndex < 0) {
            self.selectedIndex = 0;
          } else {
            self.selectedIndex--;
          }
          self._clampSelection();
          e.preventDefault();
          return;
        }

        // Enter: edit selected item
        if (e.key === 'Enter') {
          self._editSelected();
          e.preventDefault();
          return;
        }

        // d: delete selected item
        if (e.key === 'd' && !e.ctrlKey && !e.altKey && !e.metaKey) {
          self._deleteSelected();
          e.preventDefault();
          return;
        }

        // Escape: deselect
        if (e.key === 'Escape') {
          if (self.editingLine !== null) {
            self.cancelEdit();
          } else {
            self.selectedIndex = -1;
          }
          e.preventDefault();
          return;
        }
      });
    },

    // Check if an item at a given index is selected (used in templates)
    isSelected: function(index) {
      return this.selectedIndex === index;
    },
  };
}
