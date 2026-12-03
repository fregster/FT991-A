// Write every function in the current program as CSV: address,name,size (bytes).
// Run by tools/toolchain/ghidra.sh import --functions <CSV>; the CSV path is the one
// script argument. The output is derived from firmware, so it stays outside the repository.
// @category ft991a

import ghidra.app.script.GhidraScript;
import ghidra.program.model.listing.Function;
import java.io.PrintWriter;
import java.nio.charset.StandardCharsets;

public class ExportFunctions extends GhidraScript {

    @Override
    protected void run() throws Exception {
        String[] args = getScriptArgs();
        if (args.length != 1) {
            throw new IllegalArgumentException("usage: ExportFunctions.java <out.csv>");
        }
        int count = 0;
        try (PrintWriter out = new PrintWriter(args[0], StandardCharsets.UTF_8)) {
            out.println("address,name,size");
            for (Function function : currentProgram.getFunctionManager().getFunctions(true)) {
                out.printf("0x%08X,%s,%d%n",
                    function.getEntryPoint().getOffset(),
                    function.getName(),
                    function.getBody().getNumAddresses());
                count++;
            }
        }
        println("wrote " + count + " functions to " + args[0]);
    }
}
