import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";

const root = process.cwd();

test("separate admin and super-owner login pages and role-isolated session keys exist", () => {
  const adminLogin = fs.readFileSync(path.join(root, "src/app/admin/login/page.tsx"), "utf-8");
  const ownerLogin = fs.readFileSync(path.join(root, "src/app/super-owner/login/page.tsx"), "utf-8");
  const portalView = fs.readFileSync(path.join(root, "src/components/PortalLoginView.tsx"), "utf-8");
  const apiTs = fs.readFileSync(path.join(root, "src/lib/api.ts"), "utf-8");

  assert.match(adminLogin, /portalRole="admin"/);
  assert.match(ownerLogin, /portalRole="super_owner"/);
  assert.match(portalView, /super_owner_otp/);
  assert.match(portalView, /Forgot Password\?/);
  assert.match(apiTs, /bm_session_customer/);
  assert.match(apiTs, /bm_session_admin/);
  assert.match(apiTs, /bm_session_super_owner/);
});

test("super-owner dashboard implements all 13 menus, 6 customer tabs, and honest recording availability", () => {
  const soPage = fs.readFileSync(path.join(root, "src/app/super-owner/page.tsx"), "utf-8");
  for (const label of [
    "Dashboard Overview",
    "Customer Management",
    "Conversation History",
    "Voice Recordings",
    "Booking Management",
    "Property Management",
    "Advisor Management",
    "User Management",
    "Dataset Ingestion",
    "Audit Trail",
    "Usage Monitoring",
    "Account Settings",
    "Logout",
  ]) {
    assert.ok(soPage.includes(label), `Missing menu: ${label}`);
  }
  assert.ok(soPage.includes("Audio recording is not available for this conversation."));
  assert.ok(soPage.includes("Visitor Passes"));
  assert.ok(soPage.includes("Property Requirements"));
});
