"use strict";

const assert = require("node:assert/strict");
const test = require("node:test");
const { calculateMonthlyCosts } = require("../cost-calculator.js");

const typicalInputs = {
  distance: "30",
  days: "26",
  petrolPrice: "100",
  electricityPrice: "8",
  twoWheelerMileage: "45",
  evConsumption: "",
};

test("computes petrol estimate and leaves Wren comparison absent without an assumption", () => {
  const result = calculateMonthlyCosts(typicalInputs);

  assert.equal(result.valid, true);
  assert.equal(result.monthlyDistance, 780);
  assert.ok(Math.abs(result.petrolCost - 1733.3333333333333) < 1e-9);
  assert.equal(result.electricCost, null);
});

test("computes electric energy estimate only from the entered assumption", () => {
  const result = calculateMonthlyCosts({ ...typicalInputs, evConsumption: "12" });

  assert.equal(result.valid, true);
  assert.equal(result.electricCost, 748.8);
});

test("uses changed journey and price assumptions in both formulas", () => {
  const result = calculateMonthlyCosts({
    distance: "10",
    days: "20",
    petrolPrice: "90",
    electricityPrice: "6",
    twoWheelerMileage: "30",
    evConsumption: "15",
  });

  assert.equal(result.valid, true);
  assert.equal(result.monthlyDistance, 200);
  assert.equal(result.petrolCost, 600);
  assert.equal(result.electricCost, 180);
});

test("rejects missing required values, out-of-range values, and fractional day counts", () => {
  const missing = calculateMonthlyCosts({ ...typicalInputs, distance: "" });
  assert.equal(missing.valid, false);
  assert.equal(missing.errors.distance, true);

  for (const values of [
    { ...typicalInputs, distance: "501" },
    { ...typicalInputs, days: "1.5" },
    { ...typicalInputs, petrolPrice: "0" },
    { ...typicalInputs, petrolPrice: "1.05" },
    { ...typicalInputs, electricityPrice: "101" },
    { ...typicalInputs, electricityPrice: "0.15" },
    { ...typicalInputs, twoWheelerMileage: "251" },
    { ...typicalInputs, evConsumption: "0" },
    { ...typicalInputs, evConsumption: "0.15" },
  ]) {
    assert.equal(calculateMonthlyCosts(values).valid, false);
  }
});

test("accepts values at supported boundaries", () => {
  const result = calculateMonthlyCosts({
    distance: "1",
    days: "1",
    petrolPrice: "1",
    electricityPrice: "0.1",
    twoWheelerMileage: "1",
    evConsumption: "0.1",
  });

  assert.equal(result.valid, true);
  assert.equal(result.petrolCost, 1);
  assert.ok(Math.abs(result.electricCost - 0.0001) < 1e-12);
});
