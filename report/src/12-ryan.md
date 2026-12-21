## Ryan: metering and billing (role 4)

<div class="open box" markdown="1">
**Draft. Ryan checks every sentence, fills in the open places and deletes this box.** At most one page.

**Questions to answer before the demo**

1. Why does the meter charge VM hours at 0, and what would happen to an invoice if it didn't?
2. A sample every 5 minutes: what does a VM that runs for 3 minutes cost, and is that fair?
3. Who may read the audit log, who may change it, and why is the auditor a separate account?
4. What did you check yourself on the running cluster, and what did you take over from Izzudin's work?
</div>

**What I owned.** Measured service: the prices, the meter, the usage reports, the invoices and the audit log. Most of it
is in the kit already. The cloud API charges each running VM at its machine type's price, the portal turns that into
reports and monthly invoices, and the API keeps an audit log of every request. My work was to decide what we charge
for, to make the kit's additional meter (`vdc_meter.py`) count the rest, and to prove on our cluster that a customer
gets a correct bill.

**What I built.** The prices are in section 3. The meter counts three levels with one configuration
([`metrics.json`](repo:provider/metering/metrics.json), its metrics for the PaaS and the SaaS written by Izzudin):
VM hours, reserved container vCPU and tunnels for the provider; app hours and requests for the PaaS; requests and
stored notes per customer for the SaaS. Two of them are priced at 0 on purpose, so that nothing is charged twice:
the cloud already bills VM hours, and a customer's requests are already in the app's requests. The meter runs on the
hub laptop under its own provider account `meter`, and the audit log is read by a separate `auditor` account that
can change nothing: the one who checks is not the one who changes.

**What went wrong.** {{write: Ryan | what went wrong on the cluster. A finding from the preparation: the portal was started without `--meter-config`, so the invoices would have shown VM hours only and none of the meter's charges. Found by reading the kit's portal documentation, fixed in TESTING.md 1.10 before the meter ran}}

**The result.** {{result: first and last sample of the meter, and the total of tenant paas | evidence/provider/cluster-meter-report.txt}}
{{file: evidence/provider/cluster-invoice-paas.pdf | invoice of the tenant paas}};
{{file: evidence/provider/cluster-audit-events.csv | audit log}}.

**What I learned.** A meter only knows what it sees in each round. While it doesn't run, nothing is billed, and a
router lost with its laptop takes up to five minutes of requests with it. We chose to charge too little rather than
to estimate. {{write: Ryan | one or two sentences of your own: what you would do differently, and what a real provider does that our kit doesn't}}
