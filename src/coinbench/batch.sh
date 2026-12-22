#!/bin/bash
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=1
#SBATCH --time=01:15:00
#SBATCH --mem=11G
# Set partition/account as required by the cluster, or give them in sbatchOptions:
##SBATCH --partition=
##SBATCH --account=
# Uncomment to keep other jobs off the node (cleaner timings, slower throughput):
##SBATCH --exclusive

# coinbench's batch script. coinbench runs it as
#   sbatch [options] batch.sh [VAR=value ...] EXECUTABLE ARGS...      (SLURM)
#   bash batch.sh [VAR=value ...] EXECUTABLE ARGS...                  (locally, and under PBS)
# with the output directory as the working directory. Options given to sbatch on the command
# line (a configuration's sbatchOptions) override the #SBATCH lines above.
#
# Before and after the run, this prints "harness:" lines that coinbench reads: the
# environment set for the run, the host, the executable and a checksum of it and of the COIN-OR
# libraries it loads (version banners often say only "devel"), the arguments, the contents of
# any parameter file (passed with -f or -param), the exit code and the elapsed time of the
# whole job, including reading the instance. A job killed by the scheduler never prints the
# end lines; the reason is then in the .err file.

while [ $# -gt 0 ] && [[ "$1" == [A-Za-z_]*=* ]]; do
   export "$1"
   echo "harness: env $1"
   shift
done
exe=$1
echo "harness: host $(hostname) job ${SLURM_JOB_ID:-${PBS_JOBID:-none}} start $(date '+%Y-%m-%d %H:%M:%S')"
echo "harness: exe $exe sha256 $(sha256sum "$exe" 2>/dev/null | cut -c1-16)"
for lib in $(ldd "$exe" 2>/dev/null | awk '/lib(Mibs|Blis|Bcps|Alps|Sym|OsiSym|Cbc|CbcSolver|OsiCbc|Clp|OsiClp|Cgl|Osi|CoinUtils)[.-]/ {print $3}'); do
   echo "harness: lib $lib sha256 $(sha256sum "$lib" | cut -c1-16)"
done
echo "harness: args ${*:2}"
prev=
for a in "${@:2}"; do
   if [ "$prev" = "-f" ] || [ "$prev" = "-param" ]; then
      [ -r "$a" ] && sed 's/^/harness: param /' "$a"
   fi
   prev=$a
done

# Keep a core file if the solver crashes. A scheduler may pass on a soft limit of 0. The kernel
# writes core or core.PID into the working directory, which a whole scenario shares, so it is
# renamed below to core.JOBID, which the "harness: host ... job JOBID" line ties to its .out.
ulimit -S -c unlimited 2>/dev/null || ulimit -S -c "$(ulimit -H -c)"
echo "harness: corelimit $(ulimit -S -c) pattern $(cat /proc/sys/kernel/core_pattern 2>/dev/null)"

start=$(date +%s.%N)
# In the background only to learn its PID (stdbuf execs the solver, so the PID is the solver's).
stdbuf -oL "$@" &
pid=$!
wait $pid
rc=$?
end=$(date +%s.%N)
echo
if [ $rc -gt 128 ]; then
   id=${SLURM_JOB_ID:-${PBS_JOBID:-$pid}}
   for c in core.$pid core; do
      if [ -f "$c" ]; then
         mv "$c" "core.$id"
         echo "harness: core $PWD/core.$id"
         break
      fi
   done
fi
echo "harness: exit $rc elapsed $(awk -v s="$start" -v e="$end" 'BEGIN {printf "%.2f", e - s}')"
