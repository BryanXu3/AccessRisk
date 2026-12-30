# Core checks require only the Python environment and the bundled fixtures.
LAB_PYTHON ?= .venv/bin/python
.PHONY: verify verify-studies verify-public verify-browser verify-labs

verify: verify-studies
	"$(LAB_PYTHON)" -m pytest -q -rs
	"$(LAB_PYTHON)" -m ruff check src scripts tests research/review_transfer research/representation_check research/joint_withdrawal research/review_commit research/withdrawal_transfer research/withdrawal_calendar research/grant_reconciliation research/role_transition research/transition_review research/odoo_sales research/paired_review research/term_review research/role_split research/blind_review research/quote_scope

verify-studies:
	"$(LAB_PYTHON)" -I -S -B research/quote_scope/independent/assess.py . --check research/quote_scope/independent/summary.json
	"$(LAB_PYTHON)" -I -S -B research/quote_scope/independent/checks.py .
	"$(LAB_PYTHON)" -I -S -B research/quote_scope/run.py --check
	"$(LAB_PYTHON)" -I -S -B research/quote_scope/end/run.py --check
	"$(LAB_PYTHON)" -I -S -B research/quote_scope/contacts/run.py --check
	"$(LAB_PYTHON)" -I -S -B research/quote_scope/combined_view.py --check
	"$(LAB_PYTHON)" -I -S -B research/quote_scope/waves/run.py --check
	"$(LAB_PYTHON)" -I -S -B research/blind_review/signoff/joint.py --check
	"$(LAB_PYTHON)" -I -S -B research/blind_review/signoff/queue_study.py --check
	"$(LAB_PYTHON)" -I -S -B research/blind_review/signoff/run.py --check
	"$(LAB_PYTHON)" -I -S -B research/blind_review/signoff/audit.py
	"$(LAB_PYTHON)" -I -S -B research/blind_review/run.py --check
	"$(LAB_PYTHON)" -I -S -B research/role_split/run.py --check
	"$(LAB_PYTHON)" -I -S -B research/term_review/desk/run.py --check
	"$(LAB_PYTHON)" -I -S -B research/term_review/desk/controls.py --check
	"$(LAB_PYTHON)" -I -S -B research/term_review/handoff_lab/run.py --check
	"$(LAB_PYTHON)" -I -S -B research/term_review/handoff_lab/run.py --compare research/term_review/handoff_lab/repeat.json
	"$(LAB_PYTHON)" -I -S -B research/term_review/routes.py --check
	"$(LAB_PYTHON)" -I -S -B research/term_review/controls.py --check
	"$(LAB_PYTHON)" -I -S -B research/term_review/run.py --check
	"$(LAB_PYTHON)" -I -S -B research/term_review/run.py --compare research/term_review/repeat.json
	"$(LAB_PYTHON)" -I -S -B research/term_review/calendar_grid.py --check
	"$(LAB_PYTHON)" -I -S -B research/paired_review/run.py --check
	"$(LAB_PYTHON)" -I -S -B research/odoo_sales/audit.py --check
	"$(LAB_PYTHON)" -I -S -B research/odoo_sales/order.py --all
	"$(LAB_PYTHON)" -I -S -B research/role_transition/run.py --check
	"$(LAB_PYTHON)" -I -S -B research/role_transition/build_web.py --check
	"$(LAB_PYTHON)" -I -S -B research/transition_review/activity.py --check
	"$(LAB_PYTHON)" -I -S -B research/transition_review/demo.py --check
	"$(LAB_PYTHON)" -I -S -B research/transition_review/acceptance.py
	"$(LAB_PYTHON)" -I -S -B research/transition_review/roster_test.py
	"$(LAB_PYTHON)" -I -S -B research/grant_reconciliation/run.py --check
	"$(LAB_PYTHON)" -I -S -B research/grant_reconciliation/enumerate_cells.py --check
	"$(LAB_PYTHON)" -I -S -B research/grant_reconciliation/database/run.py --check
	"$(LAB_PYTHON)" -I -S -B research/grant_reconciliation/audit/run.py --check
	"$(LAB_PYTHON)" -I -S -B research/grant_reconciliation/audit/minimize.py --check
	"$(LAB_PYTHON)" -I -S -B research/grant_reconciliation/shared/run.py --check
	"$(LAB_PYTHON)" -I -S -B research/grant_reconciliation/shared/verify.py
	"$(LAB_PYTHON)" -I -S -B research/grant_reconciliation/shared/verify_live.py
	"$(LAB_PYTHON)" -I -S -B research/grant_reconciliation/shared/planner/run.py --check
	"$(LAB_PYTHON)" -I -S -B research/grant_reconciliation/shared/planner/test_planner.py
	"$(LAB_PYTHON)" -I -S -B research/grant_reconciliation/export_web.py --check
	"$(LAB_PYTHON)" -I -S -B scripts/review_schedule.py --check
	"$(LAB_PYTHON)" -I -S -B scripts/explain_schedule.py --check
	"$(LAB_PYTHON)" -I -S -B scripts/render_schedule.py --check
	"$(LAB_PYTHON)" -I -S -B scripts/verify_joint_preview.py --check
	"$(LAB_PYTHON)" -I -S -B research/joint_withdrawal/run.py --check > /dev/null
	"$(LAB_PYTHON)" -I -S -B research/withdrawal_transfer/run.py --check > /dev/null
	"$(LAB_PYTHON)" -I -S -B research/withdrawal_transfer/export_view.py --check
	"$(LAB_PYTHON)" -I -S -B research/withdrawal_calendar/run.py --check
	"$(LAB_PYTHON)" -I -S -B research/withdrawal_calendar/options/run.py --check
	"$(LAB_PYTHON)" -I -S -B research/withdrawal_calendar/compact/run.py --check
	"$(LAB_PYTHON)" -I -S -B research/withdrawal_calendar/compact/frontier.py --check
	"$(LAB_PYTHON)" -I -S -B research/withdrawal_calendar/compact/order/run.py --check
	"$(LAB_PYTHON)" -I -S -B research/withdrawal_calendar/compact/order/mixed.py --check
	"$(LAB_PYTHON)" -I -S -B scripts/export_calendar_web.py --check
	"$(LAB_PYTHON)" -I -S -B research/review_commit/run.py
	"$(LAB_PYTHON)" -I -S -B research/review_commit/export_view.py --check
	"$(LAB_PYTHON)" -I -S -B research/review_transfer/verify.py
	"$(LAB_PYTHON)" -I -S -B research/review_transfer/pooling/verify.py
	"$(LAB_PYTHON)" -I -S -B research/representation_check/verify.py
	@set -e; for study in inspect_enterprise_catalog study_governance study_catalog_changes \
		study_least_privilege study_governance_batch rehearse_access build_intake_view \
		study_field_trials study_row_trials study_case_pairing study_catalog_influence \
		study_shared_review study_purpose_review; do \
		echo "Checking $$study"; "$(LAB_PYTHON)" -B "scripts/$$study.py" --check; \
	done
	"$(LAB_PYTHON)" -B scripts/verify_peer_scopes.py
	"$(LAB_PYTHON)" -B scripts/verify_influence_oracle.py
	"$(LAB_PYTHON)" -B scripts/verify_shared_oracle.py
	"$(LAB_PYTHON)" -B scripts/verify_purpose_oracle.py
	"$(LAB_PYTHON)" -B scripts/verify_review_terms.py

verify-public:
	"$(LAB_PYTHON)" -B scripts/study_approval_queue.py --check
	"$(LAB_PYTHON)" -B scripts/verify_approval_oracle.py
	"$(LAB_PYTHON)" -B scripts/study_public_entitlements.py --check
	"$(LAB_PYTHON)" -B scripts/verify_entitlements_oracle.py --page
	"$(LAB_PYTHON)" -B scripts/study_iam_replay.py --check

verify-browser:
	"$(LAB_PYTHON)" -B research/quote_scope/browser.py --browser chromium
	"$(LAB_PYTHON)" -B research/quote_scope/combined_browser.py --browser chromium
	"$(LAB_PYTHON)" -B research/quote_scope/waves/browser.py --browser chromium
	"$(LAB_PYTHON)" -B research/quote_scope/end/browser.py --browser chromium
	"$(LAB_PYTHON)" -B research/blind_review/browser.py --browser chromium
	"$(LAB_PYTHON)" -B research/role_split/verify_web.py --browser chromium
	"$(LAB_PYTHON)" -B research/term_review/desk/verify_queue_web.py
	"$(LAB_PYTHON)" -B research/term_review/verify_handoff_web.py
	"$(LAB_PYTHON)" -B research/term_review/verify_controls.py
	"$(LAB_PYTHON)" -B research/term_review/verify_web.py
	"$(LAB_PYTHON)" -B research/paired_review/verify_web.py
	"$(LAB_PYTHON)" -B research/transition_review/verify_web.py
	"$(LAB_PYTHON)" -B research/grant_reconciliation/audit/verify_web.py
	@set -e; for check in static_site governance_web grant_acceptance_web grant_comparison_web team_web bounds_web review_view drift_lab \
		enterprise_map directory_web influence_web governance_batch_web joint_web schedule_web public_groups_web changes_web intake_web \
		field_trials_web case_pairing_web approval_queue_web shared_web purpose_web; do \
		echo "Checking $$check"; "$(LAB_PYTHON)" -B "scripts/verify_$$check.py"; \
	done

verify-labs: verify-studies verify-public verify-browser
