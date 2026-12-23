#!/usr/bin/env bash
set -eo pipefail

if [[ $# != 2 || ($1 != package && $1 != link && $1 != host) ]]; then
    echo "usage: $0 {package|link|host} OUTPUT_DIRECTORY" >&2
    exit 2
fi
stage=$1
source_dir=$(cd -- "$(dirname -- "$0")" && pwd)
mkdir -p -- "$2"
cd -- "$2"
umask 077

if [[ $stage == host ]]; then
    source "/opt/xilinx/xrt/setup.sh"
    g++ -std=c++17 -O2 -Wall -Wextra -Werror -isystem "$XILINX_XRT/include" \
        "$source_dir/smoke.cpp" -L"$XILINX_XRT/lib" -lxrt_coreutil -pthread -o qpu_u280_smoke
    exit
fi

source "/home/tools/Vitis/2022.2/settings64.sh"
source "/opt/xilinx/xrt/setup.sh"
platform_name=xilinx_u280_gen3x16_xdma_1_202211_1
platform="/opt/xilinx/platforms/$platform_name/$platform_name.xpfm"
test -r "$platform"
df -hP .
if [[ $stage == package ]]; then
    vivado -mode batch -nojournal -source "$source_dir/package.tcl" -log package.log
else
    test -s qpu_u280.xo
    v++ --link --target hw --platform "$platform" --save-temps \
        --temp_dir link --log_dir link-logs --report_dir reports \
        --clock.id 2:qpu_u280_1.ap_clk --connectivity.nk qpu_u280:1:qpu_u280_1 \
        --vivado.synth.jobs 1 --vivado.impl.jobs 1 \
        --vivado.param general.maxThreads=2 --output qpu_u280.xclbin qpu_u280.xo
    xclbinutil --input qpu_u280.xclbin --info > xclbin.info
    sha256sum qpu_u280.xo qpu_u280.xclbin > SHA256SUMS
fi
