import React from "react";

export default function AirlockPanel({
  plans,
  status,
  onStatusChange,
  onRefresh,
  onApprove,
  onExecute,
}) {
  return (
    <section className="panel">
      <h2>Airlock Queue</h2>
      <div className="row">
        <label>
          Status filter
          <select value={status} onChange={(event) => onStatusChange(event.target.value)}>
            <option value="">All</option>
            <option value="PENDING">PENDING</option>
            <option value="DRAFT">DRAFT</option>
            <option value="APPROVED">APPROVED</option>
            <option value="EXECUTED">EXECUTED</option>
            <option value="CANCELLED">CANCELLED</option>
          </select>
        </label>
        <button onClick={onRefresh}>Refresh</button>
      </div>
      <div className="scroll">
        {plans.map((plan) => (
          <div className="entry" key={plan.plan_id}>
            <strong>
              {plan.action_type} ({plan.status})
            </strong>
            <div>{plan.plan_id}</div>
            <div className="row">
              <button onClick={() => onApprove(plan)}>Approve</button>
              <button
                onClick={() => onExecute(plan)}
                disabled={plan.status !== "APPROVED"}
              >
                Execute
              </button>
            </div>
          </div>
        ))}
      </div>
    </section>
  );
}
