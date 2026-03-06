---
name: lowcode-crm-builder
description: Use when you need to build a low-code CRM system from conversation requirements, including data model, forms, workflows, permissions, and acceptance checks.
---

# Lowcode CRM Builder

## When to use
- User asks to build/create/design a low-code system.
- User asks for CRM scaffolding from business language.
- User asks for low-code learning plan + implementation tasks + test strategy.

## Core workflow
1. Clarify scope: business line, core objects, approval flow, reporting period.
2. Build domain model: customer, contact, opportunity, contract, receivable, activity.
3. Design forms/lists: input forms, search panels, management views, export views.
4. Design workflows: launch, approve, reject, terminate, and SLA.
5. Define permissions: role/menu/data scope for sales, manager, finance, admin.
6. Produce validation matrix: happy path, rejection path, permission boundary, data consistency.

## Output contract
- Always return:
  - Learning tasks (from low-code docs)
  - Development tasks (implementation plan)
  - CRM blueprint (model + form + workflow + permission)
  - AI assist prompts for platform co-building
  - Self-check matrix

## References
- `references/learning-plan.md`
- `references/crm-blueprint-template.md`
- `references/validation-checklist.md`

