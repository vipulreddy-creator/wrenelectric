(() => {
  "use strict";

  const limits = Object.freeze({
    distance: { min: 1, max: 500, integer: true },
    days: { min: 1, max: 31, integer: true },
    petrolPrice: { min: 1, max: 500, step: 0.1 },
    electricityPrice: { min: 0.1, max: 100, step: 0.1 },
    twoWheelerMileage: { min: 1, max: 250, step: 0.1 },
    evConsumption: { min: 0.1, max: 100, step: 0.1, optional: true },
  });

  const calculateMonthlyCosts = (input) => {
    const values = {};
    const errors = {};

    for (const [name, rule] of Object.entries(limits)) {
      const raw = input[name];
      if (rule.optional && (raw === "" || raw === null || raw === undefined)) {
        values[name] = null;
        continue;
      }

      const value = typeof raw === "number" ? raw : Number(raw);
      const stepUnits = rule.step ? (value - rule.min) / rule.step : 0;
      const stepMismatch =
        rule.step && Math.abs(stepUnits - Math.round(stepUnits)) > Number.EPSILON * 8;
      if (
        !Number.isFinite(value) ||
        value < rule.min ||
        value > rule.max ||
        (rule.integer && !Number.isInteger(value)) ||
        stepMismatch
      ) {
        errors[name] = true;
        continue;
      }
      values[name] = value;
    }

    if (Object.keys(errors).length > 0) {
      return { valid: false, errors };
    }

    const monthlyDistance = values.distance * values.days;
    const petrolCost = (monthlyDistance / values.twoWheelerMileage) * values.petrolPrice;
    const electricCost =
      values.evConsumption === null
        ? null
        : (monthlyDistance * values.evConsumption * values.electricityPrice) / 100;

    return {
      valid: true,
      errors,
      monthlyDistance,
      petrolCost,
      electricCost,
    };
  };

  const api = Object.freeze({ calculateMonthlyCosts });
  if (typeof module === "object" && module.exports) module.exports = api;
  if (typeof window !== "undefined") window.WrenRunningCost = api;
})();
