'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const os = require('node:os');

const { loadCredentials, CredentialsNotFoundError } = require('../credentials');

// Helper: create a temp workspace dir
function tmpDir() {
  return fs.mkdtempSync(path.join(os.tmpdir(), 'mae209-creds-'));
}

// Helper: clean env vars and force cache refresh
function withCleanEnv(fn) {
  const saved = {
    JIRA_URL: process.env.JIRA_URL,
    JIRA_USERNAME: process.env.JIRA_USERNAME,
    JIRA_API_TOKEN: process.env.JIRA_API_TOKEN,
  };
  delete process.env.JIRA_URL;
  delete process.env.JIRA_USERNAME;
  delete process.env.JIRA_API_TOKEN;
  try {
    return fn();
  } finally {
    for (const [k, v] of Object.entries(saved)) {
      if (v === undefined) delete process.env[k];
      else process.env[k] = v;
    }
  }
}

// U5: env vars take priority over .mcp.json
test('U5: env vars take priority over .mcp.json', () => {
  const dir = tmpDir();
  // Write .mcp.json with different token
  fs.writeFileSync(path.join(dir, '.mcp.json'), JSON.stringify({
    mcpServers: {
      atlassian: { env: { JIRA_URL: 'https://mcp.example.com', JIRA_USERNAME: 'mcp@ex.com', JIRA_API_TOKEN: 'mcp-token' } },
    },
  }));

  process.env.JIRA_URL = 'https://env.example.com';
  process.env.JIRA_USERNAME = 'env@ex.com';
  process.env.JIRA_API_TOKEN = 'env-token';
  try {
    const creds = loadCredentials({ workspaceRoot: dir, force: true });
    assert.equal(creds.source, 'env');
    assert.equal(creds.jiraUrl, 'https://env.example.com');
  } finally {
    delete process.env.JIRA_URL;
    delete process.env.JIRA_USERNAME;
    delete process.env.JIRA_API_TOKEN;
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

// U6: falls back to .mcp.json when env is absent
test('U6: falls back to .mcp.json when env is absent', () => {
  const dir = tmpDir();
  fs.writeFileSync(path.join(dir, '.mcp.json'), JSON.stringify({
    mcpServers: {
      atlassian: { env: { JIRA_URL: 'https://mcp.example.com', JIRA_USERNAME: 'mcp@ex.com', JIRA_API_TOKEN: 'mcp-token' } },
    },
  }));

  withCleanEnv(() => {
    const creds = loadCredentials({ workspaceRoot: dir, force: true });
    assert.equal(creds.source, 'mcpJson');
    assert.equal(creds.jiraUrl, 'https://mcp.example.com');
  });

  fs.rmSync(dir, { recursive: true, force: true });
});

// U12: .greenlight-context.json jira block takes priority over env (pms-cli.py와 같은 순서)
test('U12: .greenlight-context.json jira block takes priority over env', () => {
  const dir = tmpDir();
  fs.writeFileSync(path.join(dir, '.greenlight-context.json'), JSON.stringify({
    jira: { url: 'https://ctx.example.com', username: 'ctx@ex.com', apiToken: 'ctx-token', project: 'X' },
  }));

  process.env.JIRA_URL = 'https://env.example.com';
  process.env.JIRA_USERNAME = 'env@ex.com';
  process.env.JIRA_API_TOKEN = 'env-token';
  try {
    const creds = loadCredentials({ workspaceRoot: dir, force: true });
    assert.equal(creds.source, 'contextBlock');
    assert.equal(creds.jiraUrl, 'https://ctx.example.com');
    assert.equal(creds.email, 'ctx@ex.com');
  } finally {
    delete process.env.JIRA_URL;
    delete process.env.JIRA_USERNAME;
    delete process.env.JIRA_API_TOKEN;
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

// U7: throws CredentialsNotFoundError when all sources miss
test('U7: throws CredentialsNotFoundError when all sources miss', () => {
  const dir = tmpDir();
  // No .mcp.json, no other files in a temp workspace

  withCleanEnv(() => {
    // Provide a fake workspaceRoot so it won't accidentally find real files
    assert.throws(
      () => loadCredentials({ workspaceRoot: dir, force: true }),
      (err) => err instanceof CredentialsNotFoundError
    );
  });

  fs.rmSync(dir, { recursive: true, force: true });
});

// U9: walk-up finds .mcp.json from a subdirectory of the workspace root
test('U9: walk-up finds .mcp.json from a subdirectory', () => {
  const dir = tmpDir();
  fs.writeFileSync(path.join(dir, '.mcp.json'), JSON.stringify({
    mcpServers: {
      atlassian: { env: { JIRA_URL: 'https://walkup.example.com', JIRA_USERNAME: 'u@e.com', JIRA_API_TOKEN: 'tok' } },
    },
  }));
  // Create a nested subdir and treat it as the starting workspaceRoot.
  const subdir = path.join(dir, 'scripts', 'dashboard', 'web');
  fs.mkdirSync(subdir, { recursive: true });

  withCleanEnv(() => {
    const creds = loadCredentials({ workspaceRoot: subdir, force: true });
    assert.equal(creds.source, 'mcpJson');
    assert.equal(creds.jiraUrl, 'https://walkup.example.com');
  });

  fs.rmSync(dir, { recursive: true, force: true });
});

// U10: walk-up finds .claude/settings.local.json from a subdirectory
test('U10: walk-up finds .claude/settings.local.json from a subdirectory', () => {
  const dir = tmpDir();
  fs.mkdirSync(path.join(dir, '.claude'), { recursive: true });
  fs.writeFileSync(path.join(dir, '.claude', 'settings.local.json'), JSON.stringify({
    mcpServers: {
      atlassian: { env: { JIRA_URL: 'https://settingsup.example.com', JIRA_USERNAME: 'u@e.com', JIRA_API_TOKEN: 'tok' } },
    },
  }));
  const subdir = path.join(dir, 'scripts', 'dashboard');
  fs.mkdirSync(subdir, { recursive: true });

  withCleanEnv(() => {
    const creds = loadCredentials({ workspaceRoot: subdir, force: true });
    assert.equal(creds.source, 'settingsLocal');
    assert.equal(creds.jiraUrl, 'https://settingsup.example.com');
  });

  fs.rmSync(dir, { recursive: true, force: true });
});

// U11: ~/.claude.json projects[] key matches workspaceRoot across path separators
// (registry는 '\', claude.json projects 키는 '/'를 쓸 수 있다)
test('U11: claudeJson projects[] matches workspaceRoot across path separators', () => {
  const home = tmpDir();
  const wsSlash = 'C:/fake/ws/llm-router';
  const wsBackslash = 'C:\\fake\\ws\\llm-router';
  fs.writeFileSync(path.join(home, '.claude.json'), JSON.stringify({
    projects: {
      [wsSlash]: {
        mcpServers: {
          atlassian: { env: { JIRA_URL: 'https://proj.example.com', JIRA_USERNAME: 'u@e.com', JIRA_API_TOKEN: 'tok' } },
        },
      },
    },
  }));

  const origHome = os.homedir;
  os.homedir = () => home;
  try {
    withCleanEnv(() => {
      const creds = loadCredentials({ workspaceRoot: wsBackslash, force: true });
      assert.equal(creds.source, 'claudeJsonProj');
      assert.equal(creds.jiraUrl, 'https://proj.example.com');
    });
  } finally {
    os.homedir = origHome;
    fs.rmSync(home, { recursive: true, force: true });
  }
});

// U8: second call returns cached result without re-reading fs (mock spy)
test('U8: second call uses cache (no extra fs.readFileSync calls)', () => {
  const dir = tmpDir();
  fs.writeFileSync(path.join(dir, '.mcp.json'), JSON.stringify({
    mcpServers: {
      atlassian: { env: { JIRA_URL: 'https://cached.example.com', JIRA_USERNAME: 'u@e.com', JIRA_API_TOKEN: 'tok' } },
    },
  }));

  withCleanEnv(() => {
    // First call (force=true to ensure fresh)
    const first = loadCredentials({ workspaceRoot: dir, force: true });
    assert.equal(first.source, 'mcpJson');

    // Spy on fs.readFileSync
    let readCount = 0;
    const orig = fs.readFileSync;
    fs.readFileSync = (...args) => { readCount++; return orig.apply(fs, args); };
    try {
      const second = loadCredentials({ workspaceRoot: dir });
      assert.equal(readCount, 0, 'should not call fs.readFileSync on second call');
      assert.equal(second.jiraUrl, first.jiraUrl);
    } finally {
      fs.readFileSync = orig;
    }
  });

  fs.rmSync(dir, { recursive: true, force: true });
});

test('Easy Redmine 레포에서는 남은 Jira 자격증명을 쓰지 않는다', () => {
  const dir = tmpDir();
  fs.writeFileSync(path.join(dir, '.greenlight-context.json'), JSON.stringify({ pms: 'easyredmine', jira: { url: 'u', username: 'n', apiToken: 't' } }));
  withCleanEnv(() => {
    process.env.JIRA_URL = 'https://x'; process.env.JIRA_USERNAME = 'n'; process.env.JIRA_API_TOKEN = 't';
    assert.throws(() => loadCredentials({ workspaceRoot: dir, force: true }), CredentialsNotFoundError);
  });
});
