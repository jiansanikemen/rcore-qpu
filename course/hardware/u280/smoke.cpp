#include <experimental/xrt_ip.h>
#include <xrt/xrt_device.h>

#include <chrono>
#include <cstdint>
#include <cstdlib>
#include <iostream>
#include <stdexcept>
#include <string>
#include <thread>

namespace {
using namespace std::chrono_literals;

enum Register : std::uint32_t {
    version = 0x00, status = 0x04, control = 0x08, job_id = 0x0c,
    exec_ticks = 0x10, seed = 0x14, result = 0x18, irq_status = 0x1c,
    error_code = 0x20, irq_enable = 0x24, busy_lo = 0x28, busy_hi = 0x2c,
};
enum State : std::uint32_t { idle = 0, busy = 1, done = 2, error = 3 };
constexpr std::uint32_t start = 1;
constexpr std::uint32_t ack = 2;

void expect(const char* field, std::uint64_t actual, std::uint64_t expected)
{
    if (actual != expected)
        throw std::runtime_error(std::string(field) + ": observed " +
                                 std::to_string(actual) + ", expected " +
                                 std::to_string(expected));
}

std::uint32_t wait_for_completion(const xrt::ip& ip)
{
    const auto deadline = std::chrono::steady_clock::now() + 2s;
    do {
        const auto state = ip.read_register(status);
        if (state == done || state == error)
            return state;
        std::this_thread::sleep_for(50us);
    } while (std::chrono::steady_clock::now() < deadline);
    throw std::runtime_error("timed out polling QPU STATUS");
}

std::uint64_t busy_ticks(const xrt::ip& ip)
{
    for (int attempt = 0; attempt < 3; ++attempt) {
        const auto high = ip.read_register(busy_hi);
        const auto low = ip.read_register(busy_lo);
        if (high == ip.read_register(busy_hi))
            return (std::uint64_t{high} << 32) | low;
    }
    throw std::runtime_error("could not read stable BUSY counter");
}

void acknowledge(xrt::ip& ip)
{
    ip.write_register(control, ack);
    expect("STATUS after ACK", ip.read_register(status), idle);
    expect("IRQ_STATUS after ACK", ip.read_register(irq_status), 0);
}

void smoke(xrt::ip& ip)
{
    expect("VERSION", ip.read_register(version), 0x00010000);
    expect("initial STATUS", ip.read_register(status), idle);
    expect("initial IRQ_STATUS", ip.read_register(irq_status), 0);
    ip.write_register(irq_enable, 0);

    constexpr std::uint32_t test_job = 17, test_seed = 0xc0ffee, ticks = 20000;
    const auto before = busy_ticks(ip);
    ip.write_register(job_id, test_job);
    ip.write_register(seed, test_seed);
    ip.write_register(exec_ticks, ticks);
    const auto submitted = std::chrono::steady_clock::now();
    ip.write_register(control, start);
    expect("completion STATUS", wait_for_completion(ip), done);
    const auto elapsed = std::chrono::steady_clock::now() - submitted;
    expect("completed JOB_ID", ip.read_register(job_id), test_job);
    expect("RESULT", ip.read_register(result), test_seed ^ test_job);
    expect("ERROR_CODE", ip.read_register(error_code), 0);
    expect("completion IRQ_STATUS", ip.read_register(irq_status), 1);
    expect("BUSY counter delta", busy_ticks(ip) - before, ticks);
    acknowledge(ip);

    const auto after = busy_ticks(ip);
    ip.write_register(exec_ticks, 0);
    ip.write_register(control, start);
    expect("zero-tick STATUS", wait_for_completion(ip), error);
    expect("zero-tick ERROR_CODE", ip.read_register(error_code), 3);
    expect("error IRQ_STATUS", ip.read_register(irq_status), 1);
    expect("error BUSY counter delta", busy_ticks(ip) - after, 0);
    acknowledge(ip);

    std::cout << "PASS U280 MMIO polling: RESULT, BUSY ticks, error, IRQ_STATUS and ACK"
              << " host_poll_ns=" << std::chrono::duration_cast<std::chrono::nanoseconds>(elapsed).count()
              << " device_ticks=" << ticks << '\n';
}

bool is_pci_bdf(const std::string& bdf)
{
    if (bdf.size() != 12 || bdf[4] != ':' || bdf[7] != ':' || bdf[10] != '.' ||
        bdf[11] < '0' || bdf[11] > '7')
        return false;
    const std::string hex = "0123456789abcdefABCDEF";
    for (const auto index : {0, 1, 2, 3, 5, 6, 8, 9})
        if (hex.find(bdf[index]) == std::string::npos)
            return false;
    return true;
}

void usage(const char* command)
{
    std::cout << "Usage: " << command << " --device <allocated domain:bus:slot.function>"
              << " --load <qpu_u280.xclbin>\n"
              << "This loads the named image on the specified device and runs a polling smoke test.\n";
}
} // namespace

int main(int argc, char** argv)
{
    if (argc == 2 && std::string(argv[1]) == "--help") {
        usage(argv[0]);
        return 0;
    }
    if (argc != 5 || std::string(argv[1]) != "--device" || !is_pci_bdf(argv[2]) ||
        std::string(argv[3]) != "--load" || std::string(argv[4]).empty()) {
        usage(argv[0]);
        return 2;
    }

    try {
        if (std::getenv("XCL_EMULATION_MODE"))
            throw std::runtime_error("unset XCL_EMULATION_MODE before using the hardware smoke test");
        xrt::device device(argv[2]);
        const auto uuid = device.load_xclbin(argv[4]);
        xrt::ip ip(device, uuid, "qpu_u280:{qpu_u280_1}");
        smoke(ip);
    } catch (const std::exception& failure) {
        std::cerr << "FAIL: " << failure.what() << '\n';
        return 1;
    }
}
