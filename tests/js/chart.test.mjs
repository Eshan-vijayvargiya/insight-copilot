// Unit tests for the SVG charts (run: node --test tests/js). Written before docs/chart.js.
import { test } from "node:test";
import assert from "node:assert/strict";
import { fmt, bar, line, pie, render } from "../../docs/chart.js";

const count = (svg, tag) => (svg.match(new RegExp(`<${tag}[\\s>]`, "g")) || []).length;

test("numbers are short and readable", () => {
  assert.equal(fmt(1234), "1,234");
  assert.equal(fmt(1234567), "1.23M");
  assert.equal(fmt(12.345), "12.3");
  assert.equal(fmt(0.456), "0.46");
  assert.equal(fmt(null), "–");
});

test("bar chart draws one bar per row, at most 15, biggest first as given", () => {
  const rows = Array.from({ length: 20 }, (_, i) => [`District ${i}`, 100 - i]);
  const svg = bar(rows, 0, 1, "Listings by district");
  assert.equal(count(svg, "rect"), 15);
  assert.match(svg, /District 0/);
  assert.match(svg, /Listings by district/);
});

test("labels are escaped so data can never inject HTML", () => {
  const svg = bar([["<script>alert(1)</script>", 5], ["b", 3]], 0, 1, "t");
  assert.ok(!svg.includes("<script>") && svg.includes("&lt;script&gt;"));
});

test("negative values start from zero instead of breaking the chart", () => {
  const svg = bar([["up", 10], ["down", -5]], 0, 1, "change");
  assert.equal(count(svg, "rect"), 2);
  assert.ok(!svg.includes("NaN") && !/width="-/.test(svg));
});

test("line chart has one point per row and keeps order", () => {
  const rows = [["2019", 10], ["2020", 4], ["2021", 6], ["2022", 15]];
  const svg = line(rows, 0, 1, "Reviews per year");
  assert.equal(count(svg, "circle"), 4);
  assert.match(svg, /<polyline/);
  assert.ok(svg.indexOf("2019") < svg.indexOf("2022"));
});

test("pie chart slices add up to the whole and keep at most 8 slices", () => {
  const rows = [["Entire home", 60], ["Private room", 30], ["Shared", 10]];
  const svg = pie(rows, 0, 1, "Room types");
  assert.equal(count(svg, "path"), 3);
  assert.match(svg, /60%/);
  assert.equal(count(pie(Array.from({ length: 12 }, (_, i) => [`k${i}`, 1]), 0, 1, "x"), "path"), 8);
});

test("render picks the chart from the spec and returns nothing for bad specs", () => {
  const result = { columns: ["room_type", "listings"], rows: [["Entire", 3], ["Private", 2]] };
  assert.match(render({ type: "bar", x: "room_type", y: "listings", title: "t" }, result), /<svg/);
  assert.equal(render({ type: "bar", x: "nope", y: "listings" }, result), "");
  assert.equal(render(null, result), "");
});

test("charts can be drawn narrower for phones", () => {
  const rows = [["Vadhana", 4135], ["Huai Khwang", 3866]];
  assert.match(bar(rows, 0, 1, "t", 360), /viewBox="0 0 360 /);
  assert.match(line(rows, 0, 1, "t", 360), /viewBox="0 0 360 /);
  assert.match(render({ type: "bar", x: "a", y: "b" }, { columns: ["a", "b"], rows }, 360), /viewBox="0 0 360 /);
});
