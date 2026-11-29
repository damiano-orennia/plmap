#!/bin/sh
# Rebuild PA_power_lines_57_counties_v50.zip from its parts and check it.
cd "$(dirname "$0")" && cat PA_power_lines_57_counties_v50.zip.part-* > PA_power_lines_57_counties_v50.zip && sha256sum -c PA_power_lines_57_counties_v50.zip.sha256
