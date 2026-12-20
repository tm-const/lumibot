import React from "react";
import { describe, it, expect } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import {
  Metric,
  Notice,
  Table,
  Tabs,
  Empty,
  JsonView,
  num,
  pct,
} from "../src/components";
import { ApiError, api, query, setSession } from "../src/api";

describe("research presentation contracts", () => {
  it("preserves null and numeric zero distinctly", () => {
    expect(num(null)).toBe("—");
    expect(num(0)).toBe("0.00");
    expect(pct(0.125)).toBe("12.50%");
  });
  it("renders backend metric values without a substitute", () => {
    const html = renderToStaticMarkup(
      <Metric label="Sharpe" value={num(null)} detail="Insufficient data" />,
    );
    expect(html).toContain("Insufficient data");
    expect(html).toContain("—");
  });
  it("escapes untrusted research content", () => {
    const html = renderToStaticMarkup(
      <JsonView value={{ body: "<script>execute()</script>" }} />,
    );
    expect(html).not.toContain("<script>");
    expect(html).toContain("&lt;script&gt;");
  });
  it("exposes errors as accessible alerts", () =>
    expect(
      renderToStaticMarkup(<Notice kind="error">Data unavailable</Notice>),
    ).toContain('role="alert"'));
  it("supplies table caption and headers with missing-value state", () => {
    const html = renderToStaticMarkup(
      <Table
        rows={[{ price: null }]}
        columns={[{ accessorKey: "price", header: "Observed price" }]}
        caption="Option prices"
      />,
    );
    expect(html).toContain("Option prices");
    expect(html).toContain('scope="col"');
    expect(html).toContain("—");
  });
  it("marks selected navigation tabs", () => {
    const html = renderToStaticMarkup(
      <Tabs tabs={["One", "Two"]} selected="Two" onChange={() => {}} />,
    );
    expect(html).toContain('role="tablist"');
    expect(html).toContain('aria-selected="true"');
  });
  it("describes empty datasets", () =>
    expect(
      renderToStaticMarkup(
        <Empty title="No data">No synthetic replacement</Empty>,
      ),
    ).toContain("No synthetic replacement"));
  it("builds query strings without injecting parameters", () =>
    expect(query({ symbol: "A&B", offset: 0, missing: undefined })).toBe(
      "symbol=A%26B&offset=0",
    ));
  it("keeps API errors redacted and retains the request identifier", async () => {
    const original = globalThis.fetch;
    globalThis.fetch = async () =>
      new Response(
        JSON.stringify({
          error: { message: "Check input" },
          request_id: "synthetic-id",
        }),
        { status: 422 },
      );
    try {
      await expect(api("/pricing", {})).rejects.toMatchObject({
        status: 422,
        requestId: "synthetic-id",
        message: "Check input",
      });
    } finally {
      globalThis.fetch = original;
    }
  });
});
