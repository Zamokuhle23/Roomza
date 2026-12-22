import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");

function source(relativePath) {
  return fs.readFileSync(path.join(root, relativePath), "utf8");
}

test("Bookings is the default service tab and Rentals is a distinct tab", () => {
  const navbar = source("src/components/layout/Navbar.tsx");
  assert.match(navbar, /pathname === "\/rentals"/);
  assert.match(navbar, /aria-selected=\{!isRentals\}/);
  assert.match(navbar, /aria-selected=\{isRentals\}/);
  assert.match(navbar, /href="\/"[\s\S]{0,600}Bookings/);
  assert.match(navbar, /href="\/rentals"[\s\S]{0,600}Rentals/);
  assert.match(navbar, /href="\/landlord"[\s\S]{0,600}List (Your )?Property/);
});

test("Rentals marketplace, detail, tenant account and landlord routes exist", () => {
  for (const relativePath of [
    "src/app/rentals/page.tsx",
    "src/app/rentals/[slug]/page.tsx",
    "src/app/account/rentals/page.tsx",
    "src/app/landlord/page.tsx",
    "src/components/rentals/RentalsBrowser.tsx",
    "src/components/rentals/RentalViewingPanel.tsx",
    "src/components/rentals/LandlordDashboard.tsx",
    "src/components/admin/RentalsAdminPanel.tsx",
  ]) {
    assert.ok(fs.existsSync(path.join(root, relativePath)), `${relativePath} should exist`);
  }
  const marketplace = source("src/app/rentals/page.tsx");
  assert.match(marketplace, /RentalsBrowser/);
  assert.match(marketplace, /List Your Property/);
  const detail = source("src/components/rentals/RentalViewingPanel.tsx");
  assert.match(detail, /requestViewing/);
  assert.match(detail, /redirectToAuth\("\/login"\)/);
  assert.match(detail, /redirectToAuth\("\/register"\)/);
  assert.match(detail, /RentalPaymentBox/);
  const dashboard = source("src/components/rentals/LandlordDashboard.tsx");
  assert.match(dashboard, /Add New Property/);
  assert.match(dashboard, /Upload photos/);
  assert.match(dashboard, /Respond before|respondToViewing/);
});
