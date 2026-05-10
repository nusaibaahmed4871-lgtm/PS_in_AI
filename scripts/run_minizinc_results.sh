#!/bin/bash

set -u

PROJECT_ROOT="$(pwd)"
MODEL_DIR="$PROJECT_ROOT/minizinc"
DATA_DIR="$PROJECT_ROOT/minizinc/data"
OUT_DIR="$PROJECT_ROOT/experiments/minizinc_raw_outputs"
CSV_FILE="$PROJECT_ROOT/experiments/minizinc_results.csv"

if [ -z "${MZN_CMD:-}" ]; then
    IDE_MZN=$(find /Applications/MiniZincIDE.app -name minizinc -type f 2>/dev/null | head -1)
    if [ -n "$IDE_MZN" ]; then
        MZN_CMD="$IDE_MZN"
    else
        MZN_CMD="minizinc"
    fi
fi

SOLVER="${SOLVER:-cp-sat}"
TIME_LIMIT_MS="${TIME_LIMIT_MS:-30000}"

mkdir -p "$OUT_DIR"
mkdir -p "$PROJECT_ROOT/experiments"

echo "model,instance,solver,status,objective,total_tardiness,makespan,runtime_seconds,output_file" > "$CSV_FILE"

MODELS=(
  "pms_cpsat_style.mzn"
  "pms_classic_cp.mzn"
  "pms_time_based.mzn"
)

DATA_FILES=(
  "$DATA_DIR/ToyInstance.dzn"
  "$DATA_DIR"/PSSAI_PMS_j10*.dzn
  "$DATA_DIR"/PSSAI_PMS_j50*.dzn
  "$DATA_DIR"/PSSAI_PMS_j100*.dzn
  "$DATA_DIR"/PSSAI_PMS_j500*.dzn
)

echo "MiniZinc batch experiment"
echo "minizinc=$MZN_CMD"
echo "solver=$SOLVER"
echo "time_limit_ms=$TIME_LIMIT_MS"
echo "models=${#MODELS[@]}"
echo "csv=$CSV_FILE"
echo ""

for model_file in "${MODELS[@]}"; do
    model="$MODEL_DIR/$model_file"
    model_name=$(basename "$model" .mzn)

    if [ ! -f "$model" ]; then
        echo "missing_model=$model_file"
        continue
    fi

    for data in "${DATA_FILES[@]}"; do
        [ -e "$data" ] || continue

        data_name=$(basename "$data" .dzn)
        out_file="$OUT_DIR/${model_name}__${data_name}.out"

        echo "run model=$model_name instance=$data_name"

        start_time=$(python - <<'PY'
import time
print(time.time())
PY
)

        "$MZN_CMD" \
            --solver "$SOLVER" \
            --time-limit "$TIME_LIMIT_MS" \
            "$model" "$data" \
            > "$out_file" 2>&1

        exit_code=$?

        end_time=$(python - <<'PY'
import time
print(time.time())
PY
)

        runtime=$(python - <<PY
print(round(float("$end_time") - float("$start_time"), 3))
PY
)

        objective=$(grep -E "^objective=" "$out_file" | tail -1 | sed 's/objective=//' | sed 's/;//' | tr -d ' ')

        total_tardiness=$(grep -E "^total_tardiness=" "$out_file" | tail -1 | sed 's/total_tardiness=//' | sed 's/;//' | tr -d ' ')
        if [ -z "$total_tardiness" ]; then
            total_tardiness=$(grep -E "^tardiness=[0-9-]+;?$" "$out_file" | tail -1 | sed 's/tardiness=//' | sed 's/;//' | tr -d ' ')
        fi

        makespan=$(grep -E "^makespan=" "$out_file" | tail -1 | sed 's/makespan=//' | sed 's/;//' | tr -d ' ')

        if grep -q "UNSATISFIABLE" "$out_file"; then
            status="UNSATISFIABLE"
        elif grep -q "UNKNOWN" "$out_file"; then
            status="UNKNOWN"
        elif grep -q "==========" "$out_file"; then
            status="FINISHED"
        elif grep -q -- "----------" "$out_file"; then
            status="SATISFIED"
        elif [ "$exit_code" -ne 0 ]; then
            status="ERROR"
        else
            status="NO_OUTPUT"
        fi

        if [ -z "$objective" ]; then objective="-"; fi
        if [ -z "$total_tardiness" ]; then total_tardiness="-"; fi
        if [ -z "$makespan" ]; then makespan="-"; fi

        echo "$model_name,$data_name,$SOLVER,$status,$objective,$total_tardiness,$makespan,$runtime,$out_file" >> "$CSV_FILE"

        echo "status=$status objective=$objective total_tardiness=$total_tardiness makespan=$makespan runtime=${runtime}s"
        echo ""
    done
done

echo "complete"
echo "csv=$CSV_FILE"
echo "raw_outputs=$OUT_DIR"
