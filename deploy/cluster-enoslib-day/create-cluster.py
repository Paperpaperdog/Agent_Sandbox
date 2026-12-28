import getpass
import os
from pathlib import Path
from enoslib.api import generate_inventory, run_ansible
import enoslib as en
import time
import tomllib
import sys

DEPLOY_ROOT = Path(__file__).resolve().parent.parent
if str(DEPLOY_ROOT) not in sys.path:
    sys.path.insert(0, str(DEPLOY_ROOT))
try:
    from g5k_policy import enforce_or_exit  # noqa: E402
except ImportError:
    enforce_or_exit = None  # standalone copy without deploy/g5k_policy.py

username = getpass.getuser()
en.set_config(ansible_forks=100)
with open("00-config.toml", "rb") as f:
    config = tomllib.load(f)

cp_nodes = []
all_vm_nodes = []

cluster = config["g5k"]["cluster"]
site = config["g5k"]["site"]
duration = config["g5k"]["duration"]
configured_job_type = config["g5k"].get("job_type", ["day"])
number_servers = config["g5k"]["number_servers"]
suffix = sys.argv[1]

if enforce_or_exit is not None:
    policy = enforce_or_exit(
        walltime=duration,
        job_types=configured_job_type,
        time_window="none",
        auto_clamp_day=True,
    )
    duration = policy.walltime
    job_type = policy.job_types
    print(
        f"[g5k-policy] OK: walltime={duration} job_type={job_type} "
        f"({policy.start_paris} -> {policy.end_paris})",
        flush=True,
    )
    for w in policy.warnings:
        print(f"[g5k-policy] NOTE: {w}", flush=True)
else:
    job_type = list(configured_job_type)
    print("[g5k-policy] WARN: g5k_policy.py not found; skipping local boundary check", flush=True)

job_name = f"{site}-{cluster}-{username}-{suffix}"

prod_network = en.G5kNetworkConf(type="prod", roles=["my_network"], site=site)

conf = (
    en.G5kConf.from_settings(job_type=job_type, job_name=job_name, walltime=duration)
    .add_network_conf(prod_network)
    .add_network(
        id="not_linked_to_any_machine", type="slash_22", roles=["my_subnet"], site=site
    )
    .add_machine(
        # Pass site explicitly so EnOSlib does not enumerate every Grid'5000
        # site's clusters (a single site 503 otherwise aborts reservation).
        roles=["role0"],
        cluster=cluster,
        site=site,
        nodes=number_servers,
        primary_network=prod_network,
    ).finalize()
)

provider = en.G5k(conf)
roles, networks = provider.init()
roles = en.sync_info(roles, networks)

subnet = networks["my_subnet"]

cp = 1
w1 = config["vm"]["worker"]["number"]

vm_image = os.path.expanduser(os.environ.get("VM_IMAGE") or config["vm"]["image"])

for i in range(1):
    start = i * (cp + w1)
    virt_conf = (
        en.VMonG5kConf.from_settings(image=vm_image)
        .add_machine(
            roles=["cp"],
            number=cp,
            undercloud=roles["role0"],
            flavour_desc={"core": config["vm"]["control_plane"]["cpu"], "mem": config["vm"]["control_plane"]["memory"]},
            macs=list(subnet[0].free_macs)[start:start+cp],
        )
        .add_machine(
            roles=["member"],
            number=w1,
            undercloud=roles["role0"],
            flavour_desc={"core": config["vm"]["worker"]["cpu"], "mem": config["vm"]["worker"]["memory"]},
            macs=list(subnet[0].free_macs)[start+cp:start+cp+w1],
        ).finalize()
    )

    vmroles = en.start_virtualmachines(virt_conf,force_deploy=True)

    tempname = job_name + str(i)

    inventory_file = "kubefed_inventory_cluster"+ str(tempname) +".ini" 

    inventory = generate_inventory(vmroles, networks, inventory_file)

    cp_nodes.append(vmroles["cp"][0].address)

    all_vm_nodes.append(vmroles["cp"][0].address)

    for vm in vmroles["member"]:
        all_vm_nodes.append(vm.address)

    time.sleep(config["deployment"]["wait_before_ansible"])

    run_ansible([config["deployment"]["ansible_playbook"]],inventory_path=inventory_file)

# Truncate prior reservation leftovers — append previously mixed stale IPs into
# prepare and caused "No route to host" (OAR 4385937 / 2026-12-14 campaign).
with open("cp_node_list", "w") as f:
    for ip in cp_nodes:
        f.write(ip + "\n")

with open("all_node_list", "w") as f:
    for ip in all_vm_nodes:
        f.write(ip + "\n")