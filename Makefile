.PHONY: builder check-build-layout check-capture-policy

builder:
	python3 tools/build_release_builder.py --dos "$(DOS)" --output "$(or $(OUTPUT),stunts-rom-builder-linux-x86_64)"

check-build-layout:
	python3 tools/check_build_layout.py

check-capture-policy:
	python3 tools/test_capture_policy.py
